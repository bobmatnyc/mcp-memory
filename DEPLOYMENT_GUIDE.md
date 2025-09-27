# 🚀 Memory Service API - Deployment Guide

## Quick Start

Deploy the multi-tenant Memory Service API to Fly.io:

```bash
# 1. Prepare for deployment (installs Fly CLI if needed)
./prepare-deployment.sh

# 2. Initialize Fly app and set secrets
./deploy.sh init

# 3. Deploy to production
./deploy.sh deploy
```

## Prerequisites

1. **Fly.io Account**: Sign up at [fly.io](https://fly.io)
2. **Turso Database**: Already configured with credentials
3. **macOS/Linux**: For running deployment scripts

## Step-by-Step Deployment

### 1. Install Fly CLI and Login

Run the preparation script:

```bash
./prepare-deployment.sh
```

This will:
- Install Fly CLI if not present
- Prompt for Fly.io login if needed
- Display the credentials you'll need

### 2. Initialize Fly Application

```bash
./deploy.sh init
```

When prompted, enter these credentials:

- **DATABASE_URL**: `libsql://ai-memory-bobmatnyc.aws-us-east-1.turso.io`
- **DATABASE_AUTH_TOKEN**: `eyJhbGciOiJFZERTQSIsInR5cCI6IkpXVCJ9.eyJhIjoicnciLCJpYXQiOjE3NTY1NTk2MzcsImlkIjoiYmUyMTI0NTktYThiMC00NTNiLWI2ZTgtMTU1ZDFmNjZiNzU0IiwicmlkIjoiZjBiOWEyM2YtNTE5ZC00NzZlLTg4ZWUtNzFmZTFkNjI3Y2VlIn0.DkRcXMV06bVVKlOyuWqEfQTHFff3QBiVxT27iKNlzllxIz5bVJBjs_HhtGYLctIQFzBA2s1n7CttyJlqh1lSDw`
- **JWT_SECRET_KEY**: Press Enter to auto-generate

### 3. Deploy to Production

```bash
./deploy.sh deploy
```

Your API will be available at: `https://mcp-memory-api.fly.dev`

### 4. Verify Deployment

```bash
# Check application status
./deploy.sh status

# View logs
./deploy.sh logs

# Test the health endpoint
curl https://mcp-memory-api.fly.dev/health
```

## Integrating with Diogenes

Once deployed, update your Diogenes project to use the production API:

### Automatic Configuration

From the Diogenes project directory:

```bash
cd ~/Projects/managed/diogenes
tsx scripts/use-production-api.ts
```

This will:
1. Update `.env.local` with production API URL
2. Test the connection
3. Display next steps

### Manual Configuration

Add to your `.env.local`:

```env
MEMORY_API_URL=https://mcp-memory-api.fly.dev/api/v1
```

Then restart your Next.js development server:

```bash
npm run dev
```

## Testing Production API

### From Command Line

```bash
# Health check
curl https://mcp-memory-api.fly.dev/health

# Create a user (returns API key)
curl -X POST https://mcp-memory-api.fly.dev/api/v1/users \
  -H "Content-Type: application/json" \
  -d '{"email": "test@example.com", "name": "Test User"}'

# Create a memory (with API key)
curl -X POST https://mcp-memory-api.fly.dev/api/v1/memories \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "content": "Test memory",
    "memory_type": "experience",
    "importance": 5
  }'
```

### From Diogenes

The memory API is automatically integrated. Test it:

1. Open http://localhost:3000
2. Navigate to memory test endpoints
3. Check browser console for API calls
4. Monitor Fly.io logs: `fly logs --app mcp-memory-api`

## Monitoring & Maintenance

### View Logs

```bash
# Real-time logs
fly logs --app mcp-memory-api

# Or using helper script
./deploy.sh logs
```

### Scale Application

```bash
# Scale to 3 instances
./deploy.sh scale 3

# Check current scale
fly status --app mcp-memory-api
```

### Update Deployment

After making changes:

```bash
# Deploy updates
./deploy.sh deploy
```

### Database Management

The Turso database is managed separately. Access via:
- Turso CLI: `turso db shell ai-memory-bobmatnyc`
- Web UI: https://turso.tech/app/databases

## Cost Optimization

The deployment is configured for minimal costs:

- **Auto-stop**: Machines stop when idle
- **Min instances**: 1 (scales to 5 max)
- **Shared CPU**: Uses shared-cpu-1x
- **Memory**: 256MB RAM (sufficient for Python API)

Estimated costs:
- **Minimal usage**: ~$5/month
- **Moderate usage**: ~$20/month
- **High usage**: ~$50+/month

## Troubleshooting

### Common Issues

1. **Fly CLI not found**
   ```bash
   ./prepare-deployment.sh
   source ~/.bashrc  # or ~/.zshrc
   ```

2. **Authentication failed**
   ```bash
   fly auth login
   ```

3. **Deployment failed**
   ```bash
   # Check logs
   fly logs --app mcp-memory-api

   # SSH into container
   fly ssh console --app mcp-memory-api
   ```

4. **Database connection issues**
   - Verify DATABASE_URL and DATABASE_AUTH_TOKEN are set
   - Check Turso database is accessible
   - Review secrets: `fly secrets list --app mcp-memory-api`

5. **API not responding**
   - Check status: `fly status --app mcp-memory-api`
   - Scale up if needed: `./deploy.sh scale 2`
   - Review health check: `curl https://mcp-memory-api.fly.dev/health`

### Debug Mode

Enable debug logging:

```bash
fly secrets set LOG_LEVEL=debug --app mcp-memory-api
fly deploy --app mcp-memory-api
```

## Security Notes

1. **API Keys**: Each user gets a unique API key
2. **Multi-tenancy**: Data is isolated per user
3. **HTTPS**: All traffic is encrypted
4. **Secrets**: Stored securely in Fly.io secrets
5. **CORS**: Configure allowed origins in production

## Support

- **Fly.io Issues**: https://community.fly.io
- **API Documentation**: https://mcp-memory-api.fly.dev/api/docs
- **Turso Support**: https://turso.tech/docs
- **Project Issues**: Create issue in GitHub repository