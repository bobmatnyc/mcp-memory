#!/bin/bash
# Deployment script for Memory Service API to Fly.io

set -e

echo "🚀 Memory Service API Deployment Script"
echo "======================================="

# Check if fly CLI is installed
if ! command -v fly &> /dev/null; then
    echo "❌ Fly CLI is not installed. Please install it first:"
    echo "   curl -L https://fly.io/install.sh | sh"
    exit 1
fi

# Check if logged in to Fly
if ! fly auth whoami &> /dev/null; then
    echo "❌ Not logged in to Fly. Please log in:"
    echo "   fly auth login"
    exit 1
fi

# Parse command line arguments
ACTION=${1:-deploy}
APP_NAME="mcp-memory-api"

case $ACTION in
    init)
        echo "📦 Initializing Fly app..."
        fly apps create $APP_NAME

        echo "🔐 Setting up secrets..."
        echo "Please enter your database credentials:"

        read -p "DATABASE_URL: " DATABASE_URL
        read -p "DATABASE_AUTH_TOKEN: " DATABASE_AUTH_TOKEN
        read -p "JWT_SECRET_KEY (press enter to generate): " JWT_SECRET_KEY

        if [ -z "$JWT_SECRET_KEY" ]; then
            JWT_SECRET_KEY=$(openssl rand -hex 32)
            echo "Generated JWT_SECRET_KEY: $JWT_SECRET_KEY"
        fi

        fly secrets set \
            DATABASE_URL="$DATABASE_URL" \
            DATABASE_AUTH_TOKEN="$DATABASE_AUTH_TOKEN" \
            JWT_SECRET_KEY="$JWT_SECRET_KEY" \
            --app $APP_NAME

        echo "✅ App initialized successfully!"
        echo "Run './deploy.sh deploy' to deploy the application"
        ;;

    deploy)
        echo "🏗️ Building and deploying..."
        fly deploy --app $APP_NAME

        echo "✅ Deployment complete!"
        echo "🌐 Your API is available at: https://$APP_NAME.fly.dev"
        echo "📊 View logs: fly logs --app $APP_NAME"
        echo "📈 Check status: fly status --app $APP_NAME"
        ;;

    scale)
        echo "📈 Scaling application..."
        SCALE=${2:-2}
        fly scale count $SCALE --app $APP_NAME
        echo "✅ Scaled to $SCALE instances"
        ;;

    status)
        echo "📊 Application status:"
        fly status --app $APP_NAME
        ;;

    logs)
        echo "📜 Application logs:"
        fly logs --app $APP_NAME
        ;;

    secrets)
        echo "🔐 Application secrets:"
        fly secrets list --app $APP_NAME
        ;;

    destroy)
        echo "⚠️  WARNING: This will destroy the application!"
        read -p "Are you sure? (yes/no): " CONFIRM
        if [ "$CONFIRM" = "yes" ]; then
            fly apps destroy $APP_NAME
            echo "✅ Application destroyed"
        else
            echo "❌ Cancelled"
        fi
        ;;

    *)
        echo "Usage: ./deploy.sh [init|deploy|scale|status|logs|secrets|destroy]"
        echo ""
        echo "Commands:"
        echo "  init     - Initialize a new Fly app and set secrets"
        echo "  deploy   - Deploy the application"
        echo "  scale N  - Scale to N instances"
        echo "  status   - Show application status"
        echo "  logs     - Show application logs"
        echo "  secrets  - List application secrets"
        echo "  destroy  - Destroy the application"
        ;;
esac