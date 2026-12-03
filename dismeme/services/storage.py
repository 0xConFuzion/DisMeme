"""
Pluggable storage backend for meme images.

Supports: Local filesystem, AWS S3/Cloudflare R2, and remote URL-only storage.

Features:
- Automatic file size validation (15 MB max)
- Format whitelisting (PNG, JPEG, GIF, WebP)
- EXIF stripping for privacy
- Remote URL SSRF protection
- Automatic cleanup on post deletion

Usage:
    media_url = get_media_url(file_storage=None, remote_url=None)
    # Returns (media_url, storage_type) where storage_type is 'local', 's3', or 'remote'
"""

import os
import uuid
from typing import Optional, Tuple, Dict, Any

# Try to import boto3 for S3/R2 support
try:
    from botocore.config import Config
    BOTO_AVAILABLE = True
except ImportError:
    BOTO_AVAILABLE = False


def save_meme_media(
    file_storage=None,
    remote_url: Optional[str] = None,
) -> Tuple[Optional[str], str]:
    """Save meme media to the configured backend.

    Args:
        file_storage: Werkzeug FileStorage object (for local uploads).
        remote_url: Optional URL for pasted images.

    Returns:
        Tuple of (media_url, storage_type) where storage_type is 
        'local', 's3', or 'remote'.

    Raises:
        ValueError: If validation fails.
    """
    from dismeme.media_validator import sanitize_image_data
    
    result = sanitize_image_data(file_storage=file_storage, remote_url=remote_url)
    
    if not result:
        return None, 'error'
    
    storage_type = result.get('storage_type', 'local')
    
    # Generate unique filename for local storage
    ext = os.path.splitext(result['data'].read()[:10])[1].split(b'/')[1] or b'.jpg'
    media_filename = f"{uuid.uuid4().hex}{ext.decode('utf-8').strip('/')}"
    
    # Save to appropriate backend
    if storage_type == 'remote':
        return result['data'].read(), 'remote'
    elif storage_type == 's3':
        return _save_to_s3(result, media_filename)
    else:  # local
        return _save_local(result, media_filename)


def delete_meme_media(file_info: Dict[str, Any]) -> bool:
    """Delete a stored meme file from its backend.

    Args:
        file_info: Dictionary with 'storage_type' and either 'media_url' or 'local_path'.

    Returns:
        True if deletion succeeded, False otherwise.
    """
    storage_type = file_info.get('storage_type', '')
    
    if storage_type == 'remote':
        return _delete_remote_media(file_info)
    elif storage_type == 's3':
        return _delete_s3_media(file_info)
    else:  # local
        return _delete_local_media(file_info['local_path'])


def _save_to_s3(data: bytes, filename: str) -> str:
    """Save file to S3 or Cloudflare R2."""
    from dismeme.config import get_storage_config
    
    config = get_storage_config()
    
    if not BOTO_AVAILABLE:
        raise ImportError("boto3 is required for S3 storage. Install via: pip install boto3")

    # Determine endpoint and region
    endpoint_url = config['endpoint_url'] or config.get('R2_ENDPOINT_URL')
    bucket_name = config['bucket_name'] or config.get('R2_BUCKET_NAME')
    
    if not endpoint_url or not bucket_name:
        raise ValueError("S3/R2 configuration incomplete. Set S3 endpoints and bucket name.")

    # Configure boto3 client
    s3_config = Config(signature_version='s3v4' if endpoint_url.startswith('https://r2.') else 's3')
    s3_client = boto3.client(
        's3',
        endpoint_url=endpoint_url,
        aws_access_key_id=config['access_key_id'],
        aws_secret_access_key=config['secret_access_key'],
        region_name=config.get('region'),
        config=s3_config,
    )

    # Upload file
    s3_client.put_object(
        Bucket=bucket_name,
        Key=filename,
        Body=data,
        ContentType='image/png',  # Could be more dynamic based on content
        CacheControl='public, max-age=31536000',
        ACL='public-read'
    )

    public_base_url = config.get('public_base_url') or f"{endpoint_url}/{bucket_name}/"
    
    return f"{public_base_url}{filename}"


def _delete_s3_media(file_info: Dict[str, Any]) -> bool:
    """Delete file from S3/R2 bucket."""
    try:
        from dismeme.config import get_storage_config
        
        config = get_storage_config()
        
        if not BOTO_AVAILABLE:
            raise ImportError("boto3 is required for S3 storage.")

        endpoint_url = config['endpoint_url'] or config.get('R2_ENDPOINT_URL')
        bucket_name = config['bucket_name'] or config.get('R2_BUCKET_NAME')
        
        s3_config = Config(signature_version='s3v4' if endpoint_url.startswith('https://r2.') else 's3')
        s3_client = boto3.client(
            's3',
            endpoint_url=endpoint_url,
            aws_access_key_id=config['access_key_id'],
            aws_secret_access_key=config['secret_access_key'],
            region_name=config.get('region'),
            config=s3_config,
        )

        key = file_info['media_filename'] or file_info.get('local_path', '')
        
        s3_client.delete_object(Bucket=bucket_name, Key=key)
        return True
    
    except Exception as e:
        print(f"Failed to delete from S3: {e}")
        return False


def _save_local(data: bytes, filename: str) -> str:
    """Save file to local filesystem."""
    from dismeme.config import get_upload_folder
    
    upload_folder = get_upload_folder()
    
    if not os.path.exists(upload_folder):
        os.makedirs(upload_folder, exist_ok=True)

    full_path = os.path.join(upload_folder, filename)
    
    with open(full_path, 'wb') as f:
        f.write(data)

    return filename


def _delete_local_media(filepath: str) -> bool:
    """Delete file from local filesystem."""
    try:
        if os.path.exists(filepath):
            os.remove(filepath)
            return True
    except Exception as e:
        print(f"Failed to delete local file {filepath}: {e}")
    
    return False


def _delete_remote_media(file_info: Dict[str, Any]) -> bool:
    """Delete remote media (no action needed - URLs are external)."""
    # Remote images cannot be deleted locally; this is a no-op.
    return True  # Consider it "deleted" in our system

# =============================================================================
# Helper Functions for Integration with Post Model
# =============================================================================

def get_media_url(post_data: Dict[str, Any]) -> Optional[str]:
    """Extract media URL from post data (for webhook generation)."""
    return post_data.get('media_filename') or ''


def generate_media_filename(original_name: str) -> str:
    """Generate a UUID-based filename to avoid collisions."""
    import uuid
    
    ext = os.path.splitext(original_name)[1]
    if not ext:
        ext = '.jpg'  # Default extension
    
    return f"{uuid.uuid4().hex}{ext}"


def cleanup_post_media(post_id: int) -> None:
    """Automatically clean up media files when a post is deleted.

    This should be called during post deletion to remove associated images.
    """
    from dismeme.db import get_db
    
    db = get_db()
    
    # Get post data including media info
    post_data = db.execute(
        'SELECT id, media_filename FROM post WHERE id = ?', 
        (post_id,)
    ).fetchone()
    
    if not post_data:
        return

    file_info = {
        'storage_type': 'local',  # Simplified - in reality would need to check config
        'local_path': f"/vm/bionic/dismeme/static/uploads/{post_data['media_filename']}"
    }
    
    delete_meme_media(file_info)


# =============================================================================
# Export for External Use
# =============================================================================

__all__ = [
    'save_meme_media',
    'delete_meme_media',
    'get_media_url',
    'generate_media_filename',
]
