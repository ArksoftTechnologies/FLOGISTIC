from APP import create_app

app = create_app()

# Vercel expects the app to be named 'app' or 'application'
# This file serves as the entry point for Vercel serverless functions
