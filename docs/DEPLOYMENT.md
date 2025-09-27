# Deployment Guide - Memory Service API

## 🚀 Quick Start

Deploy the multi-tenant Memory Service API to Fly.io in minutes:

```bash
# 1. Install Fly CLI
curl -L https://fly.io/install.sh | sh

# 2. Login to Fly
fly auth login

# 3. Initialize and deploy
./deploy.sh init
./deploy.sh deploy
```

## 📋 Prerequisites

1. **Fly.io Account**: Sign up at [fly.io](https://fly.io)
2. **Turso Database**: Your existing Turso credentials
3. **Fly CLI**: Install from [fly.io/docs/getting-started/installing-flyctl](https://fly.io/docs/getting-started/installing-flyctl/)

## 🔧 Configuration

### Environment Variables

The following secrets must be set for the application to work:

```bash
# Required
DATABASE_URL=libsql://your-database.turso.io
DATABASE_AUTH_TOKEN=your-auth-token
JWT_SECRET_KEY=your-secret-key

# Optional (for future features)
REDIS_URL=redis://your-redis-instance
```

### Setting Secrets

Use the Fly CLI to set secrets:

```bash
fly secrets set DATABASE_URL="libsql://..." --app mcp-memory-api
fly secrets set DATABASE_AUTH_TOKEN="eyJ..." --app mcp-memory-api
fly secrets set JWT_SECRET_KEY="your-secret-key" --app mcp-memory-api
```

## 🚀 Deployment Steps

### 1. Initial Setup

```bash
# Clone the repository
git clone https://github.com/yourusername/mcp-memory.git
cd mcp-memory

# Initialize Fly app
./deploy.sh init
```

### 2. Deploy Application

```bash
# Deploy to Fly.io
./deploy.sh deploy
```

### 3. Verify Deployment

```bash
# Check status
./deploy.sh status

# View logs
./deploy.sh logs

# Test the API
curl https://mcp-memory-api.fly.dev/health
```

## 📊 Auto-Scaling

The application is configured with auto-scaling:

- **Min Instances**: 1
- **Max Instances**: 5
- **CPU Threshold**: 80%
- **Memory Threshold**: 90%

Manual scaling:

```bash
# Scale to 3 instances
./deploy.sh scale 3
```

## 🔐 Multi-Tenant Security

Each API request requires authentication:

```bash
# Create a user and get API key
curl -X POST https://mcp-memory-api.fly.dev/api/v1/users \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "name": "Test User"}'

# Use the API key in requests
curl https://mcp-memory-api.fly.dev/api/v1/memories \
  -H "Authorization: Bearer YOUR_API_KEY"
```

## 🌍 Regions

By default, the app deploys to `iad` (US East). To deploy to other regions:

```toml
# Edit fly.toml
primary_region = "sjc"  # San Jose
# or
primary_region = "fra"  # Frankfurt
# or
primary_region = "syd"  # Sydney
```

Available regions:

```bash
fly platform regions
```

## 📈 Monitoring

### Health Checks

The application has built-in health checks:

- **Endpoint**: `/health`
- **Interval**: 30 seconds
- **Timeout**: 5 seconds

### Metrics

Metrics are available at `/metrics` for Prometheus integration.

### Logs

View real-time logs:

```bash
fly logs --app mcp-memory-api
```

## 🔄 Continuous Deployment

### GitHub Actions

Create `.github/workflows/deploy.yml`:

```yaml
name: Deploy to Fly.io

on:
  push:
    branches: [main]

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3

      - uses: superfly/flyctl-actions/setup-flyctl@master

      - run: flyctl deploy --remote-only
        env:
          FLY_API_TOKEN: ${{ secrets.FLY_API_TOKEN }}
```

### Setup GitHub Secrets

1. Get your Fly API token:
   ```bash
   fly auth token
   ```

2. Add to GitHub repository secrets as `FLY_API_TOKEN`

## 🛠️ Maintenance

### Database Migrations

Migrations run automatically on deployment. To run manually:

```bash
fly ssh console --app mcp-memory-api
cd /app
python -m migrations.apply
```

### Backup

The Turso database handles backups automatically. To export user data:

```bash
curl https://mcp-memory-api.fly.dev/api/v1/export \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -o backup.json
```

### Updates

```bash
# Update code
git pull origin main

# Deploy update
./deploy.sh deploy
```

## 🚨 Troubleshooting

### Common Issues

1. **Database Connection Failed**
   - Verify `DATABASE_URL` and `DATABASE_AUTH_TOKEN` are set correctly
   - Check Turso database is accessible

2. **Authentication Errors**
   - Ensure API key is included in Authorization header
   - Check user exists in database

3. **High Latency**
   - Scale up instances: `./deploy.sh scale 3`
   - Check region proximity to users

### Debug Mode

Enable debug logging:

```bash
fly secrets set LOG_LEVEL=debug --app mcp-memory-api
fly deploy --app mcp-memory-api
```

### SSH Access

For debugging:

```bash
fly ssh console --app mcp-memory-api
```

## 💰 Cost Optimization

Tips to minimize costs:

1. **Auto-stop enabled**: Machines stop when idle
2. **Minimal resources**: Start with 256MB RAM
3. **Single region**: Deploy to one region initially
4. **Shared CPU**: Use shared CPU tier

Estimated monthly cost:
- **Minimal**: ~$5/month (1 instance, auto-stop)
- **Standard**: ~$20/month (2-3 instances)
- **High Traffic**: ~$50+/month (5+ instances)

## 📚 Additional Resources

- [Fly.io Documentation](https://fly.io/docs/)
- [FastAPI Documentation](https://fastapi.tiangolo.com/)
- [Turso Documentation](https://turso.tech/docs)
- [API Documentation](https://mcp-memory-api.fly.dev/api/docs)

## 🆘 Support

For issues or questions:

1. Check the [troubleshooting section](#-troubleshooting)
2. View application logs: `./deploy.sh logs`
3. Open an issue on GitHub
4. Contact Fly.io support for infrastructure issues