document.addEventListener('DOMContentLoaded', function() {
  // Add event listener to reaction buttons
  document.querySelectorAll('.btn-reaction').forEach(btn => {
    btn.addEventListener('click', async function(e) {
      e.preventDefault();
      
      const postId = this.getAttribute('data-post-id');
      const emoji = this.getAttribute('data-emoji');
      
      // Show loading state
      this.disabled = true;
      this.textContent = '⏳';
      
      try {
        // Send AJAX request to toggle reaction
        const response = await fetch(`/api/posts/${postId}/react`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrf_token') || ''
          },
          body: JSON.stringify({ emoji: emoji })
        });
        
        const data = await response.json();
        
        // Update UI optimistically
        updateReactionCount(this, data.action, data.user_reactions);
        
        if (!response.ok) {
          throw new Error('Request failed');
        }
      } catch (error) {
        // Revert changes on error
        this.disabled = false;
        this.textContent = '+😊';
        
        if (error.message.includes('Access denied') || !window.userLoggedIn) {
          flash('Please log in to react.', 'warning');
        } else {
          flash('Failed to update reaction. Please try again.', 'danger');
        }
      }
    });
  });
  
  // Add event listener to quick-picker button
  document.getElementById('add-reaction-btn').addEventListener('click', function(e) {
    e.preventDefault();
    
    const postId = this.getAttribute('data-post-id');
    const emoji = this.getAttribute('data-emoji');
    
    // Show loading state
    this.disabled = true;
    this.textContent = '⏳';
    
    try {
      // Send AJAX request to toggle reaction
      const response = await fetch(`/api/posts/${postId}/react`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCookie('csrf_token') || ''
        },
        body: JSON.stringify({ emoji: emoji })
      });
      
      const data = await response.json();
      
      // Update UI optimistically
      updateReactionCount(this, data.action, data.user_reactions);
    } catch (error) {
      this.disabled = false;
      this.textContent = '+😊';
    }
  });
});

function updateReactionCount(buttonElement, action, userReactionsList) {
  // Update button text based on action
  if (action === 'added') {
    buttonElement.classList.add('active');
    buttonElement.classList.remove('btn-reaction');
    buttonElement.classList.add('badge-reaction-active');
  } else {
    buttonElement.classList.remove('active');
    buttonElement.classList.add('btn-reaction');
  }
  
  // Update counts for each reaction
  const emoji = buttonElement.getAttribute('data-emoji');
  const counts = action === 'added' 
    ? { [emoji]: userReactionsList.length + (userReactionsList.includes(emoji) ? 1 : 0) }
    : { [emoji]: userReactionsList.length };
  
  // Update all reaction badges in this post
  document.querySelectorAll('.badge-reaction').forEach(badge => {
    const emoji = badge.getAttribute('data-emoji');
    if (emoji === emoji) {
      badge.textContent = emoji + ' ' + counts[emoji];
    }
  });
}

function getCookie(name) {
  let cookieValue = null;
  const cookies = document.cookie.split(';');
  for (let i = 0; i < cookies.length; i++) {
    let cookie = cookies[i].trim();
    if (cookie.substring(0, name.length + 1) === (name + '=')) {
      return decodeURIComponent(cookie.substring(name.length + 1));
    }
  }
  return null;
}

function flash(message, type) {
  // Create a temporary toast notification
  const toast = document.createElement('div');
  toast.className = `alert alert-${type} alert-dismissible fade show`;
  toast.innerHTML = message + '<button type="button" class="btn-close btn-close-white bg-' + type + '" data-bs-dismiss="toast"></button>';
  document.body.appendChild(toast);
  
  setTimeout(() => {
    if (toast.parentNode) toast.remove();
  }, 3000);
}

// Check if user is logged in
function checkUserLoggedIn() {
  return !!document.querySelector('.navbar-nav .btn-primary') || localStorage.getItem('user_logged_in');
}

window.userLoggedIn = checkUserLoggedIn;
