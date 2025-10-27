#!/bin/bash

# ComfyUI GCP Storage Setup Script
# This script helps set up GCP Cloud Storage integration for ComfyUI

set -e

echo "ComfyUI GCP Storage Setup"
echo "========================="

# Function to check if command exists
command_exists() {
    command -v "$1" >/dev/null 2>&1
}

# Check if gcloud CLI is installed
if ! command_exists gcloud; then
    echo "❌ Google Cloud CLI not found. Please install it first:"
    echo "   https://cloud.google.com/sdk/docs/install"
    exit 1
fi

# Check if user is authenticated
if ! gcloud auth list --filter=status:ACTIVE --format="value(account)" | head -1 > /dev/null; then
    echo "❌ Not authenticated with Google Cloud. Please run:"
    echo "   gcloud auth login"
    exit 1
fi

# Get current project
CURRENT_PROJECT=$(gcloud config get-value project 2>/dev/null || echo "")
if [ -z "$CURRENT_PROJECT" ]; then
    echo "❌ No default project set. Please set one:"
    echo "   gcloud config set project YOUR_PROJECT_ID"
    exit 1
fi

echo "✅ Using project: $CURRENT_PROJECT"

# Prompt for bucket name
read -p "Enter bucket name for ComfyUI storage [$CURRENT_PROJECT-comfyui]: " BUCKET_NAME
BUCKET_NAME=${BUCKET_NAME:-"$CURRENT_PROJECT-comfyui"}

# Check if bucket exists
if gsutil ls -b gs://$BUCKET_NAME >/dev/null 2>&1; then
    echo "✅ Bucket gs://$BUCKET_NAME already exists"
else
    echo "Creating bucket gs://$BUCKET_NAME..."
    
    # Prompt for region
    echo "Available regions:"
    echo "  us-central1 (Iowa)"
    echo "  us-east1 (South Carolina)"
    echo "  us-west1 (Oregon)"
    echo "  europe-west1 (Belgium)"
    echo "  asia-east1 (Taiwan)"
    
    read -p "Enter region [us-central1]: " REGION
    REGION=${REGION:-"us-central1"}
    
    gsutil mb -p $CURRENT_PROJECT -c STANDARD -l $REGION gs://$BUCKET_NAME
    echo "✅ Created bucket gs://$BUCKET_NAME"
fi

# Create bucket structure
echo "Setting up bucket structure..."
echo "Creating folder structure in bucket..."

# Create necessary directories
gsutil -m cp -r /dev/null gs://$BUCKET_NAME/models/ 2>/dev/null || echo "models/ folder ready"
gsutil -m cp -r /dev/null gs://$BUCKET_NAME/inputs/ 2>/dev/null || echo "inputs/ folder ready"
gsutil -m cp -r /dev/null gs://$BUCKET_NAME/outputs/ 2>/dev/null || echo "outputs/ folder ready"
gsutil -m cp -r /dev/null gs://$BUCKET_NAME/user/ 2>/dev/null || echo "user/ folder ready"
gsutil -m cp -r /dev/null gs://$BUCKET_NAME/workflows/ 2>/dev/null || echo "workflows/ folder ready"

# Set up service account for ComfyUI
SERVICE_ACCOUNT_NAME="comfyui-storage"
SERVICE_ACCOUNT_EMAIL="$SERVICE_ACCOUNT_NAME@$CURRENT_PROJECT.iam.gserviceaccount.com"

echo "Setting up service account..."

# Check if service account exists
if gcloud iam service-accounts describe $SERVICE_ACCOUNT_EMAIL >/dev/null 2>&1; then
    echo "✅ Service account $SERVICE_ACCOUNT_EMAIL already exists"
else
    gcloud iam service-accounts create $SERVICE_ACCOUNT_NAME \
        --display-name="ComfyUI Storage Service Account" \
        --description="Service account for ComfyUI to access Cloud Storage"
    echo "✅ Created service account $SERVICE_ACCOUNT_EMAIL"
fi

# Grant necessary permissions
echo "Granting storage permissions..."
gsutil iam ch serviceAccount:$SERVICE_ACCOUNT_EMAIL:objectAdmin gs://$BUCKET_NAME
gcloud projects add-iam-policy-binding $CURRENT_PROJECT \
    --member="serviceAccount:$SERVICE_ACCOUNT_EMAIL" \
    --role="roles/storage.objectAdmin"

# Create and download service account key
KEY_FILE="$HOME/comfyui-gcp-credentials.json"
if [ ! -f "$KEY_FILE" ]; then
    echo "Creating service account key..."
    gcloud iam service-accounts keys create $KEY_FILE \
        --iam-account=$SERVICE_ACCOUNT_EMAIL
    echo "✅ Service account key saved to $KEY_FILE"
else
    echo "✅ Service account key already exists at $KEY_FILE"
fi

# Create environment configuration
ENV_FILE="$HOME/.comfyui-gcp.env"
cat > $ENV_FILE << EOF
# ComfyUI GCP Storage Configuration
export GCP_PROJECT_ID="$CURRENT_PROJECT"
export GCP_STORAGE_BUCKET="$BUCKET_NAME"
export GOOGLE_APPLICATION_CREDENTIALS="$KEY_FILE"

# Optional: Enable GCP storage on startup
# export COMFYUI_ENABLE_GCP_STORAGE="true"
EOF

echo "✅ Environment configuration saved to $ENV_FILE"

# Install Python dependencies
echo "Installing Python dependencies..."
pip install google-cloud-storage google-auth google-auth-oauthlib google-auth-httplib2

echo ""
echo "🎉 Setup complete!"
echo ""
echo "To use GCP Storage with ComfyUI:"
echo "1. Source the environment file:"
echo "   source $ENV_FILE"
echo ""
echo "2. Or add these environment variables to your shell profile:"
echo "   export GCP_PROJECT_ID=\"$CURRENT_PROJECT\""
echo "   export GCP_STORAGE_BUCKET=\"$BUCKET_NAME\""
echo "   export GOOGLE_APPLICATION_CREDENTIALS=\"$KEY_FILE\""
echo ""
echo "3. Restart ComfyUI to load the GCP Storage nodes"
echo ""
echo "Bucket structure created:"
echo "  gs://$BUCKET_NAME/models/     - Model files"
echo "  gs://$BUCKET_NAME/inputs/     - Input images/files"
echo "  gs://$BUCKET_NAME/outputs/    - Generated outputs"
echo "  gs://$BUCKET_NAME/user/       - User data"
echo "  gs://$BUCKET_NAME/workflows/  - Saved workflows"
echo ""
echo "You can now upload your existing models to the bucket:"
echo "  gsutil -m cp -r ./models/* gs://$BUCKET_NAME/models/"