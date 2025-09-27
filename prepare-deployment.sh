#!/bin/bash
# Deployment preparation script for Memory Service API

set -e

echo "🚀 Memory Service API - Deployment Preparation"
echo "=============================================="

# Check if fly CLI is installed
if ! command -v fly &> /dev/null; then
    echo "📦 Installing Fly CLI..."
    curl -L https://fly.io/install.sh | sh
    export PATH="$HOME/.fly/bin:$PATH"
    echo "✅ Fly CLI installed"
else
    echo "✅ Fly CLI already installed"
fi

# Check if logged in to Fly
if ! fly auth whoami &> /dev/null; then
    echo "🔐 Please log in to Fly.io:"
    fly auth login
else
    echo "✅ Already logged in to Fly.io as $(fly auth whoami)"
fi

echo ""
echo "📝 Next steps for deployment:"
echo "1. Run: ./deploy.sh init"
echo "2. When prompted, enter these credentials:"
echo ""
echo "DATABASE_URL: libsql://ai-memory-bobmatnyc.aws-us-east-1.turso.io"
echo "DATABASE_AUTH_TOKEN: eyJhbGciOiJFZERTQSIsInR5cCI6IkpXVCJ9.eyJhIjoicnciLCJpYXQiOjE3NTY1NTk2MzcsImlkIjoiYmUyMTI0NTktYThiMC00NTNiLWI2ZTgtMTU1ZDFmNjZiNzU0IiwicmlkIjoiZjBiOWEyM2YtNTE5ZC00NzZlLTg4ZWUtNzFmZTFkNjI3Y2VlIn0.DkRcXMV06bVVKlOyuWqEfQTHFff3QBiVxT27iKNlzllxIz5bVJBjs_HhtGYLctIQFzBA2s1n7CttyJlqh1lSDw"
echo "JWT_SECRET_KEY: (press enter to auto-generate)"
echo ""
echo "3. Run: ./deploy.sh deploy"
echo "4. Your API will be available at: https://mcp-memory-api.fly.dev"