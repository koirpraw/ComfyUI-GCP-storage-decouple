# ComfyUI GCP Cloud Storage Migration Guide

This guide walks you through migrating your ComfyUI installation from local disk storage to Google Cloud Platform (GCP) Cloud Storage, enabling stateless operation for better scalability.

## Overview

The migration involves:
1. Setting up GCP Cloud Storage
2. Installing the GCP storage integration
3. Migrating existing data
4. Configuring automatic storage management
5. Validating the setup

## Prerequisites

- ComfyUI installation on GCP with L4 GPU
- Google Cloud SDK (`gcloud`) installed
- Appropriate GCP permissions
- Python environment with pip

## Step 1: Install Google Cloud SDK (if not already installed)

```bash
# For Ubuntu/Debian
curl https://packages.cloud.google.com/apt/doc/apt-key.gpg | sudo apt-key add -
echo "deb https://packages.cloud.google.com/apt cloud-sdk main" | sudo tee -a /etc/apt/sources.list.d/google-cloud-sdk.list
sudo apt-get update && sudo apt-get install google-cloud-sdk

# Authenticate
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
```

## Step 2: Automated Setup

The easiest way is to use the automated setup script:

```bash
cd /home/prawegko/ComfyUI/custom_nodes/comfyui-gcp-storage/
./setup_gcp_storage.sh
```

This script will:
- Create a Cloud Storage bucket
- Set up service account and permissions
- Generate credentials
- Install Python dependencies
- Create environment configuration

## Step 3: Manual Setup (Alternative)

If you prefer manual setup or the automated script fails:

### 3.1 Create Cloud Storage Bucket

```bash
# Set variables
export PROJECT_ID="your-project-id"
export BUCKET_NAME="$PROJECT_ID-comfyui"
export REGION="us-central1"

# Create bucket
gsutil mb -p $PROJECT_ID -c STANDARD -l $REGION gs://$BUCKET_NAME
#gcloud command
gcloud storage buckets create gs://$BUCKET_NAME --location=$REGION

# Create folder structure
gsutil -m cp -r /dev/null gs://$BUCKET_NAME/models/ 2>/dev/null || true
gsutil -m cp -r /dev/null gs://$BUCKET_NAME/inputs/ 2>/dev/null || true
gsutil -m cp -r /dev/null gs://$BUCKET_NAME/outputs/ 2>/dev/null || true
gsutil -m cp -r /dev/null gs://$BUCKET_NAME/user/ 2>/dev/null || true
gsutil -m cp -r /dev/null gs://$BUCKET_NAME/workflows/ 2>/dev/null || true

#gcloud
gcloud storage cp -r /dev/null gs://$BUCKET_NAME/models/ 2>/dev/null || true
gcloud storage cp -r /dev/null gs://$BUCKET_NAME/inputs/ 2>/dev/null || true
gcloud storage cp -r /dev/null gs://$BUCKET_NAME/outputs/ 2>/dev/null || true
gcloud storage cp -r /dev/null gs://$BUCKET_NAME/user/ 2>/dev/null || true
gcloud storage cp -r /dev/null gs://$BUCKET_NAME/workflows/ 2>/dev/null || true
```

### 3.2 Create Service Account

```bash
# Create service account
gcloud iam service-accounts create comfyui-storage \
    --display-name="ComfyUI Storage Service Account"

# Grant permissions
SERVICE_ACCOUNT_EMAIL="comfyui-storage@$PROJECT_ID.iam.gserviceaccount.com"
gsutil iam ch serviceAccount:$SERVICE_ACCOUNT_EMAIL:objectAdmin gs://$BUCKET_NAME
gcloud projects add-iam-policy-binding $PROJECT_ID \
    --member="serviceAccount:$SERVICE_ACCOUNT_EMAIL" \
    --role="roles/storage.objectAdmin"

# Create and download key
gcloud iam service-accounts keys create ~/comfyui-gcp-credentials.json \
    --iam-account=$SERVICE_ACCOUNT_EMAIL
```

### 3.3 Install Python Dependencies

```bash
pip install google-cloud-storage google-auth google-auth-oauthlib google-auth-httplib2
```

### 3.4 Set Environment Variables

Create `~/.comfyui-gcp.env`:

```bash
cat > ~/.comfyui-gcp.env << EOF
export GCP_PROJECT_ID="$PROJECT_ID"
export GCP_STORAGE_BUCKET="$BUCKET_NAME"
export GOOGLE_APPLICATION_CREDENTIALS="$HOME/comfyui-gcp-credentials.json"
EOF
```

Source the environment:

```bash
source ~/.comfyui-gcp.env
```

## Step 4: Test the Integration

Test that everything is working correctly:

```bash
cd /home/prawegko/ComfyUI/custom_nodes/comfyui-gcp-storage/
./test_integration.py
```

This will run comprehensive tests to verify:
- Imports and dependencies
- GCP configuration
- Storage manager functionality
- File upload/download operations
- ComfyUI node integration

## Step 5: Migrate Existing Data

### 5.1 Check Current Data

See what data you have locally:

```bash
./migrate.py status
```

This shows:
- Current GCP configuration
- Local directory sizes and file counts
- Total storage usage

### 5.2 Migrate to Cloud Storage

Migrate your existing data (this creates backups automatically):

```bash
# Migrate all directories
./migrate.py migrate

# Or migrate specific directories
./migrate.py migrate --directories models output

# Skip backups (not recommended)
./migrate.py migrate --no-backup
```

### 5.3 Verify Migration

Check that everything was uploaded correctly:

```bash
./migrate.py verify
```

## Step 6: Enable Automatic Mode

Enable automatic GCP storage mode so ComfyUI uses Cloud Storage transparently:

```bash
echo 'export COMFYUI_ENABLE_GCP_STORAGE=true' >> ~/.comfyui-gcp.env
# when the env variable (COMFYUI_ENABLE_GCP_STORAGE) is added to .comfyui-gcp.env, just sourcing it will be enough
source ~/.comfyui-gcp.env
```

Add to your shell profile for persistence:

```bash
echo 'source ~/.comfyui-gcp.env' >> ~/.bashrc
```

## Step 7: Restart ComfyUI

Restart ComfyUI to load the new configuration:

```bash
# If running ComfyUI as a service
sudo systemctl restart comfyui

# Or if running manually
cd /home/prawegko/ComfyUI
python main.py
```

## Step 8: Validate Operation

### 8.1 Check Logs

Look for GCP storage initialization messages:

```
🚀 ComfyUI GCP Storage integration enabled
✅ Connected to GCP bucket: your-bucket-name
```

### 8.2 Test Workflow

1. Run a simple workflow that uses models
2. Check that models are downloaded from Cloud Storage
3. Verify outputs are uploaded to Cloud Storage
4. Monitor cache directory for temporary files

### 8.3 Monitor Storage

Check bucket usage:

```bash
gsutil du -sh gs://$BUCKET_NAME/*
```

## Architecture After Migration

```
┌─────────────────────────────────────────────────────┐
│                 ComfyUI Instance                    │
│                                                     │
│  ┌─────────────┐    ┌─────────────────────────────┐ │
│  │Local Cache  │    │    Storage Manager          │ │
│  │             │◄──►│                             │ │
│  │- temp/      │    │- Path mapping               │ │
│  │- cache/     │    │- Smart caching              │ │
│  │- models/*   │    │- Auto upload/download       │ │
│  └─────────────┘    └─────────────────────────────┘ │
└─────────────────────────────────────────────────────┘
                               │
                               ▼
                    ┌─────────────────────┐
                    │  GCP Cloud Storage  │
                    │                     │
                    │  gs://bucket/       │
                    │  ├── models/        │
                    │  ├── outputs/       │
                    │  ├── inputs/        │
                    │  ├── user/          │
                    │  └── workflows/     │
                    └─────────────────────┘
```

## How It Works

### Automatic Mode
- **Model Loading**: Models are automatically downloaded from Cloud Storage when needed
- **Output Saving**: Generated images/videos are automatically uploaded to Cloud Storage
- **Smart Caching**: Frequently used files are cached locally for performance
- **Transparent Operation**: No changes needed to existing workflows

### Manual Mode
- Use the GCP Storage nodes in workflows:
  - `GCP Storage Upload Image`
  - `GCP Storage Download Image`
  - `GCP Storage Upload Model`
  - `GCP Storage Download Model`
  - `GCP Storage List Files`

## Ongoing Operations

### Backup Strategy

Your data is now in Cloud Storage, but consider:

1. **Versioning**: Enable object versioning on your bucket
2. **Cross-region replication**: For disaster recovery
3. **Lifecycle policies**: To manage costs

```bash
# Enable versioning
gsutil versioning set on gs://$BUCKET_NAME

# Set lifecycle policy for cost optimization
gsutil lifecycle set lifecycle.json gs://$BUCKET_NAME
```

### Monitoring

Monitor your setup:

```bash
# Check bucket usage
gsutil du -sh gs://$BUCKET_NAME/*

# List recent uploads
gsutil ls -l gs://$BUCKET_NAME/outputs/ | tail -10

# Check ComfyUI logs
tail -f /var/log/comfyui.log | grep -i gcp
```

### Performance Optimization

1. **Cache Management**: The local cache grows over time. Clean it periodically:
   ```bash
   rm -rf /tmp/comfyui_gcs_cache/*
   ```

2. **Batch Operations**: For large migrations, use gsutil with parallel processing:
   ```bash
   gsutil -m cp -r source/* gs://bucket/destination/
   ```

3. **Regional Proximity**: Ensure your bucket is in the same region as your compute instance.

## Troubleshooting

### Common Issues

#### 1. Authentication Errors
```
google.auth.exceptions.DefaultCredentialsError
```
**Solution**: Verify `GOOGLE_APPLICATION_CREDENTIALS` points to valid JSON key file.

#### 2. Permission Denied
```
403 Forbidden
```
**Solution**: Ensure service account has Storage Admin role.

#### 3. Bucket Not Found
```
404 Not Found
```
**Solution**: Verify bucket name and project.

#### 4. Import Errors
```
ModuleNotFoundError: No module named 'google.cloud'
```
**Solution**: Install dependencies:
```bash
pip install google-cloud-storage
```

### Debug Mode

Enable detailed logging:

```bash
export COMFYUI_GCP_DEBUG=true
# Restart ComfyUI
```

### Recovery

If something goes wrong, you can:

1. **Disable automatic mode**:
   ```bash
   unset COMFYUI_ENABLE_GCP_STORAGE
   ```

2. **Download everything back**:
   ```bash
   ./migrate.py download --directories models output input user saved_workflows --overwrite
   ```

3. **Restore from backup**:
   ```bash
   # Backups are in ./backups/ by default
   cp -r backups/models_backup_* models/
   ```

## Cost Optimization

### Storage Classes
- Use Standard class for active models
- Use Nearline for older outputs
- Use Coldline for archival

### Lifecycle Policies
Set up automatic transitions:

```json
{
  "lifecycle": {
    "rule": [
      {
        "action": {"type": "SetStorageClass", "storageClass": "NEARLINE"},
        "condition": {"age": 30, "matchesPrefix": ["outputs/"]}
      },
      {
        "action": {"type": "Delete"},
        "condition": {"age": 365, "matchesPrefix": ["temp/"]}
      }
    ]
  }
}
```

### Monitoring Costs
- Set up billing alerts
- Use Cloud Storage analytics
- Review usage regularly

## Security Considerations

1. **Service Account Permissions**: Use minimal required permissions
2. **Key Rotation**: Regularly rotate service account keys
3. **Network Security**: Use private Google Access if needed
4. **Bucket Policies**: Configure appropriate IAM policies
5. **Audit Logs**: Enable Cloud Audit Logs for compliance

## Benefits After Migration

✅ **Stateless Operation**: Instance can be recreated without data loss  
✅ **Scalability**: Easy to scale compute without storage constraints  
✅ **Cost Optimization**: Pay for storage separately from compute  
✅ **Durability**: 99.999999999% (11 9's) durability  
✅ **Accessibility**: Access data from multiple instances  
✅ **Backup**: Built-in redundancy and versioning  
✅ **Integration**: Works with other GCP services  

## Next Steps

1. **Automate Deployment**: Use the stateless setup for container deployment
2. **Multi-Instance**: Run multiple ComfyUI instances sharing the same data
3. **CI/CD Integration**: Automate model updates and deployments
4. **Monitoring**: Set up comprehensive monitoring and alerting
5. **Advanced Features**: Explore Cloud Run deployment for serverless operation

---

**Note**: This migration enables your ComfyUI deployment to be truly cloud-native and scalable. The instance no longer depends on local storage for persistence, making it ideal for containerized and serverless deployments.