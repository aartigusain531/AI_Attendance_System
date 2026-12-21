#!/usr/bin/env python3
"""
AI Attendance System - Python Application Launcher
Run this script to start the complete application
"""

import sys
import os
import subprocess
import time
from pathlib import Path

# Prefer the project virtual environment for direct launcher commands.
if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent
    venv_python = (
        project_root / ".venv" / "Scripts" / "python.exe"
        if os.name == "nt"
        else project_root / ".venv" / "bin" / "python"
    )
    if venv_python.is_file() and Path(sys.executable).resolve() != venv_python.resolve():
        os.execv(str(venv_python), [str(venv_python), str(Path(__file__).resolve()), *sys.argv[1:]])

import config

# Ensure we're in the right directory
os.chdir(Path(__file__).parent)

def check_python_version():
    """Check if Python version is 3.8+"""
    if sys.version_info < (3, 8):
        print("❌ Python 3.8+ required")
        print(f"   Current version: {sys.version}")
        sys.exit(1)
    print(f"✓ Python {sys.version.split()[0]} detected")

def check_dependencies():
    """Check if required packages are installed"""
    try:
        import flask
        import flask_sqlalchemy
        import cv2
        import face_recognition
        import numpy
        import scipy
        print("✓ All dependencies installed")
        return True
    except ImportError as e:
        print(f"❌ Missing dependency: {e}")
        print("\nRun: python3 -m pip install -r requirements.txt --break-system-packages")
        return False

def create_folders():
    """Create required folders if they don't exist"""
    folders = [
        "dataset/faces",
        "dataset/voices",
        "uploads",
        "reports",
        "templates",
        "static"
    ]
    for folder in folders:
        Path(folder).mkdir(parents=True, exist_ok=True)
    print("✓ Folders created")

def initialize_database():
    """Initialize database if needed"""
    if not Path("attendance.db").exists():
        print("Initializing database...")
        from app import app, db
        with app.app_context():
            db.create_all()
        print("✓ Database initialized")
    else:
        print("✓ Database exists")

def show_welcome():
    """Display welcome message"""
    print("""
╔════════════════════════════════════════════════════════════╗
║                                                            ║
║        🤖 AI ATTENDANCE SYSTEM - PYTHON APPLICATION        ║
║                                                            ║
║              Starting Flask Server...                      ║
║                                                            ║
╚════════════════════════════════════════════════════════════╝
    """)

def show_info():
    """Display application info"""
    protocol = "https" if config.ENABLE_HTTPS else "http"
    port = config.PORT
    print(f"""
╔════════════════════════════════════════════════════════════╗
║                                                            ║
║  Application started successfully!                         ║
║                                                            ║
║  WEB INTERFACE:                                           ║
║    Local:   {protocol}://localhost:{port}                   ║
║    Network: {protocol}://<server-ip>:{port}                 ║
║                                                            ║
║  DEFAULT ADMIN:                                           ║
║    Username: admin                                         ║
║    Password: admin123                                      ║
║                                                            ║
║  PRESS CTRL+C TO STOP THE SERVER                          ║
║                                                            ║
╚════════════════════════════════════════════════════════════╝
    """)

def main():
    """Main entry point"""
    print("\n" + "="*60)
    print("   AI ATTENDANCE SYSTEM - APPLICATION LAUNCHER")
    print("="*60 + "\n")
    
    # Checks
    print("Starting checks...\n")
    check_python_version()
    
    if not check_dependencies():
        sys.exit(1)
    
    create_folders()
    
    try:
        initialize_database()
    except Exception as e:
        print(f"⚠ Warning: {e}")
    
    # Show welcome and start
    show_welcome()
    print("\nStarting Flask application...\n")
    
    time.sleep(1)
    
    # Run Flask app
    try:
        from app import app
        show_info()
        app.run(
            debug=os.getenv("FLASK_DEBUG", "0").lower() in {"1", "true", "yes"},
            host="0.0.0.0",
            port=config.PORT,
            use_reloader=False,
            ssl_context="adhoc" if config.ENABLE_HTTPS else None
        )
    except KeyboardInterrupt:
        print("\n\n✓ Server stopped by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
