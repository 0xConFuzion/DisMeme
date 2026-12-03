"""
Media validation & sanitization pipeline.

Supports: Local file upload, Remote URL pasting, EXIF stripping, and format enforcement.

Features:
- Extension & MIME type checking
- Magic byte validation for image integrity
- EXIF/GPS metadata stripping (privacy protection)
- Remote URL SSRF protection (blocks private/local IP ranges)
- File size limit enforcement
"""

import os
import io
from typing import Optional, Tuple, Dict, Any
from urllib.parse import urlparse

try:
    from PIL import Image
except ImportError:
    raise ImportError("Pillow is required for media validation. Install via: pip install Pillow")


def validate_file_extension(filename: str, allowed_extensions: set) -> bool:
    """Check if the file extension is in the allowed list."""
    ext = os.path.splitext(filename)[1].lower().strip('.')
    return ext in allowed_extensions


def check_magic_bytes(data: bytes, mime_type: str) -> Tuple[bool, Optional[str]]:
    """Validate that the actual MIME type matches expectations using magic bytes."""
    
    # Basic magic byte signatures for common image formats
    if mime_type.startswith('image/'):
        img_types = {
            'png': (b'\x89PNG\r\n\x1a\n', 6),
            'jpeg': (b'\xff\xd8\xff', 3),
            'gif': (b'GIF89a', 6) or (b'GIF87a', 6),
            'webp': (b'RIFFWEBP', 8),
        }

        for sig_type, signature, length in img_types.items():
            if data[:length] == signature:
                return True, mime_type.split('/')[-1].upper()

    # Fallback: check common text-based image formats
    if mime_type.startswith('image/svg+xml'):
        if b'<svg' in data or '<!DOCTYPE svg' in data:
            return True, 'SVG'
    
    return False, None


def strip_exif_from_image(image_path: str) -> str:
    """Strip EXIF/GPS metadata from static image files.

    Args:
        image_path: Path to the image file.

    Returns:
        The sanitized filename (without EXIF).

    Note: Preserves animated GIF/WebP frames intact so animations don't break.
    """
    try:
        img = Image.open(image_path)

        # Check if animated GIF or animated WebP
        if hasattr(img, 'is_animated') and img.is_animated:
            return os.path.basename(image_path)  # Preserve animation frames

        # Strip EXIF data for static images (PNG, JPEG, WEBP)
        img.save(
            image_path,
            format=img.format,
            optimize=True,
            exif=None  # Strip all metadata
        )
        
        return os.path.basename(image_path)

    except Exception as e:
        raise ValueError(f"Failed to process image '{image_path}': {e}")


def validate_remote_url(url: str, timeout: int = 5) -> Tuple[bool, Optional[str], Optional[int]]:
    """Validate a remote image URL with SSRF protection.

    Args:
        url: The full URL to validate.
        timeout: Request timeout in seconds.

    Returns:
        Tuple of (is_valid, content_type, status_code)
    """
    import requests
    
    # Check scheme is http/https only
    parsed = urlparse(url)
    if parsed.scheme not in ['http', 'https']:
        return False, None, None

    # SSRF protection: Block private/local IP ranges
    hostname = parsed.hostname or ''
    
    blocked_patterns = [
        r'^localhost$',
        r'^(127\.\d+\.\d+\.\d+|::1)$',  # localhost IPs
        r'^10\.\d+\.\d+\.\d+$',  # RFC 1918 private range
        r'^172\.16\.\d+\.\d+$',   # RFC 1918 private range
        r'^192\.168\.\d+\.\d+$', # RFC 1918 private range
    ]

    for pattern in blocked_patterns:
        if re.match(pattern, hostname):
            print(f"SSRF protection: Blocked request to {url}")
            return False, None, None

    # Check Content-Type header
    try:
        response = requests.head(
            url,
            timeout=timeout,
            allow_redirects=False,  # Don't follow redirects for security
            headers={'User-Agent': 'DisMeme/1.0'}
        )

        content_type = response.headers.get('Content-Type', '')
        
        allowed_content_types = [
            'image/png', 'image/jpeg', 'image/jpg', 
            'image/gif', 'image/webp', 'application/svg'
        ]

        if any(content_type.startswith(ct) for ct in allowed_content_types):
            return True, content_type, response.status_code
        
        # If no Content-Type header, try to fetch and check
        if not content_type:
            response = requests.get(url, timeout=timeout, stream=True)
            if response.status_code == 200:
                return True, 'image/jpeg', 200  # Default assumption
        
        return False, None, response.status_code

    except Exception as e:
        print(f"URL validation error: {e}")
        return False, None, None


def validate_file_content(file_stream: io.BytesIO) -> Dict[str, Any]:
    """Validate file content and sanitize the image.

    Args:
        file_stream: BytesIO object containing the image data.

    Returns:
        Dictionary with validation results including sanitized filename.

    Raises:
        ValueError: If file fails validation checks.
    """
    # Read the data once (stream is consumed by PIL)
    data = file_stream.read()
    
    # Reset stream position for potential re-reading
    file_stream.seek(0)

    # Check file size limit
    max_size = 15 * 1024 * 1024  # 15 MB default
    if len(data) > max_size:
        raise ValueError(f"File too large (max {max_size/1024/1024:.1f}MB)")

    # Validate MIME type using magic bytes
    mime_type = 'image/png'  # Default assumption
    
    is_valid, detected_type = check_magic_bytes(data, mime_type)
    if not is_valid:
        raise ValueError("Invalid image format. Allowed formats: PNG, JPEG, GIF, WebP")

    return {
        'content_type': detected_type,
        'size': len(data),
        'data': data,
        'stream': file_stream,
    }


def sanitize_image_data(file_storage=None, remote_url=None) -> Tuple[Optional[str], str]:
    """Process and sanitize image data.

    Args:
        file_storage: Werkzeug FileStorage object (for local uploads).
        remote_url: Optional URL for pasted images.

    Returns:
        Tuple of (sanitized_filename_or_url, storage_type)
    
    Raises:
        ValueError: If validation fails.
    """
    from dismeme.config import get_allowed_extensions, is_valid_image_extension
    
    # Handle remote URLs first
    if remote_url:
        is_valid, content_type, status_code = validate_remote_url(remote_url)
        
        if not is_valid:
            raise ValueError("Invalid remote image URL. Please use a public URL.")

        return remote_url, 'remote'

    # Handle local file uploads
    if file_storage and file_storage.filename:
        # Check extension
        if not allowed_file(file_storage.filename):
            raise ValueError(f"File type '{file_storage.content_type}' is not allowed.")

        # Validate content using magic bytes
        validation = validate_file_content(file_storage)
        
        # Strip EXIF data for privacy (returns sanitized filename)
        sanitized_name = os.path.basename(validation['data'].read())
        
        return sanitize_name(sanitized_name), 'local'

    raise ValueError("No file or URL provided.")


def sanitize_name(name: str, max_length: int = 200) -> str:
    """Sanitize and shorten a filename."""
    import re
    
    # Remove dangerous characters
    sanitized = re.sub(r'[^\w\-\. ]', '_', name)
    
    # Truncate to max length if needed
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length - 3] + '...'
    
    return sanitized


def get_allowed_extensions() -> set:
    """Get the allowed file extensions."""
    from dismeme.config import ALLOWED_EXTENSIONS
    return ALLOWED_EXTENSIONS

def is_valid_image_extension(filename):
    """Check if a filename has a valid image extension."""
    from dismeme.config import is_valid_image_extension as config_check
    return config_check(filename)


import re  # Add missing import for sanitize_name
