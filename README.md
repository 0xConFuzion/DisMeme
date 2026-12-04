# DisMeme Flask Application

## Project Overview

DisMeme is a Flask-based web application designed for managing and sharing meme content. The platform features Discord authentication, user profiles, content management capabilities, and administrative tools to maintain a vibrant community of meme creators and enthusiasts.

## Key Features

- **Discord Authentication**: Secure login using Discord OAuth2 for seamless user access
- **User Profiles**: Personalized user spaces with profile management capabilities
- **Content Management**: Create, view, update, and delete meme posts with rich media support
- **Admin Panel**: Comprehensive administrative tools for content moderation and user management
- **Media Handling**: Support for various image formats with validation and storage management
- **Database Integration**: SQLite database with SQLAlchemy ORM for data persistence

## Technology Stack

- **Backend**: Python Flask framework with Jinja2 templating
- **Frontend**: HTMX, Tailwind CSS, DaisyUI components
- **Database**: SQLite with SQLAlchemy ORM
- **Authentication**: Discord OAuth2 integration
- **Deployment**: Docker/Gunicorn compatible

## Project Structure

The application follows a standard Flask project structure:

```
dismeme/              # Main application package
├── __init__.py       # App creation and configuration
├── auth.py           # Authentication routes
├── blog.py           # Blog/post routes
├── admin.py          # Admin functionality
├── profile.py        # User profile routes
├── db.py             # Database initialization
├── models.py         # Database models
├── config.py         # Configuration settings
└── schema.sql        # Database schema

instance/             # Instance folder for config and database
.env                  # Environment variables
run.py                # Application entrypoint
```

## Target Audience

DisMeme is designed for:
- Meme content creators looking to share their work
- Community managers seeking tools to moderate content
- Developers interested in Flask-based web applications with authentication
- Anyone wanting to build a community-driven meme sharing platform

## Purpose and Vision

The DisMeme platform aims to provide an engaging space where users can create, share, and discover memes while maintaining community standards through its administrative features. The application demonstrates modern web development practices including secure authentication, responsive design, and scalable architecture.

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Disclaimer

This project was built with Qwen3-Coder, an AI coding assistant. The codebase reflects the collaborative development approach enabled by AI-powered tools and methodologies.