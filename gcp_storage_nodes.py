import os
import json
import logging
import tempfile
from typing import Optional, Tuple, List, Dict, Any
from io import BytesIO
from pathlib import Path
from datetime import datetime
import uuid

import folder_paths
from PIL import Image
import torch
import numpy as np

try:
    from google.cloud import storage
    from google.auth.exceptions import DefaultCredentialsError
    from google.oauth2 import service_account
    GCP_AVAILABLE = True
except ImportError:
    GCP_AVAILABLE = False
    print("Warning: Google Cloud Storage dependencies not found. Please install: pip install google-cloud-storage")

class GCPStorageConfig:
    """Configuration class for GCP Storage settings"""
    
    def __init__(self):
        self.project_id = os.getenv('GCP_PROJECT_ID')
        self.credentials_path = os.getenv('GOOGLE_APPLICATION_CREDENTIALS')
        self.bucket_name = os.getenv('GCP_STORAGE_BUCKET', 'comfyui-storage')
        self.credentials_json = os.getenv('GCP_CREDENTIALS_JSON')
        self._client = None
    
    def get_client(self):
        """Initialize and return GCP Storage client"""
        if not GCP_AVAILABLE:
            raise ImportError("Google Cloud Storage dependencies not available")
            
        if self._client is None:
            try:
                if self.credentials_json:
                    # Use JSON credentials from environment variable
                    credentials_info = json.loads(self.credentials_json)
                    credentials = service_account.Credentials.from_service_account_info(credentials_info)
                    self._client = storage.Client(credentials=credentials, project=self.project_id)
                elif self.credentials_path and os.path.exists(self.credentials_path):
                    # Use service account file
                    self._client = storage.Client.from_service_account_json(
                        self.credentials_path, project=self.project_id
                    )
                else:
                    # Use default credentials (for GCP instances with service account)
                    self._client = storage.Client(project=self.project_id)
            except Exception as e:
                logging.error(f"Failed to initialize GCP Storage client: {e}")
                raise
        return self._client
    
    def get_bucket(self):
        """Get the configured storage bucket"""
        client = self.get_client()
        return client.bucket(self.bucket_name)

# Global config instance
gcp_config = GCPStorageConfig()

class GCPStorageUploadImage:
    """Node for uploading images to GCP Cloud Storage"""
    
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "images": ("IMAGE",),
                "bucket_path": ("STRING", {"default": "outputs/images/", "tooltip": "Path in bucket to store images"}),
                "filename_prefix": ("STRING", {"default": "ComfyUI", "tooltip": "Prefix for generated filenames"}),
                "format": (["PNG", "JPEG", "WEBP"], {"default": "PNG"}),
                "quality": ("INT", {"default": 95, "min": 1, "max": 100, "tooltip": "Quality for JPEG/WEBP"}),
                "naming_scheme": (["timestamp_uuid", "simple_counter"], {"default": "timestamp_uuid", "tooltip": "Unique naming: timestamp_uuid or simple counter"}),
            },
            "optional": {
                "bucket_name": ("STRING", {"default": "", "tooltip": "Override default bucket name"}),
            }
        }
    
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("gcs_urls", "local_filenames")
    FUNCTION = "upload_images"
    OUTPUT_NODE = True
    CATEGORY = "GCP Storage"
    
    def upload_images(self, images, bucket_path, filename_prefix, format, quality, naming_scheme, bucket_name=""):
        if not GCP_AVAILABLE:
            raise RuntimeError("Google Cloud Storage dependencies not available")
        
        try:
            bucket = gcp_config.get_bucket() if not bucket_name else gcp_config.get_client().bucket(bucket_name)
            
            gcs_urls = []
            local_filenames = []
            
            for i, image in enumerate(images):
                # Convert tensor to PIL Image
                img_array = 255.0 * image.cpu().numpy()
                img = Image.fromarray(np.clip(img_array, 0, 255).astype(np.uint8))
                
                # Generate filename based on naming scheme
                if naming_scheme == "timestamp_uuid":
                    # Generate unique filename with timestamp and UUID
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    unique_id = str(uuid.uuid4())[:8]  # Short UUID for uniqueness
                    if len(images) > 1:
                        filename = f"{filename_prefix}_{timestamp}_{unique_id}_{i:03d}.{format.lower()}"
                    else:
                        filename = f"{filename_prefix}_{timestamp}_{unique_id}.{format.lower()}"
                else:  # simple_counter
                    filename = f"{filename_prefix}_{i:05d}.{format.lower()}"
                
                blob_name = os.path.join(bucket_path, filename).replace("\\", "/")
                
                # Convert image to bytes
                img_bytes = BytesIO()
                if format == "PNG":
                    img.save(img_bytes, format="PNG", optimize=True)
                elif format == "JPEG":
                    img.save(img_bytes, format="JPEG", quality=quality, optimize=True)
                elif format == "WEBP":
                    img.save(img_bytes, format="WEBP", quality=quality, optimize=True)
                
                # Upload to GCS
                blob = bucket.blob(blob_name)
                blob.upload_from_string(
                    img_bytes.getvalue(),
                    content_type=f"image/{format.lower()}"
                )
                
                # Make blob publicly readable (optional - configure based on your needs)
                # blob.make_public()
                
                gcs_url = f"gs://{bucket.name}/{blob_name}"
                gcs_urls.append(gcs_url)
                local_filenames.append(filename)
                
                logging.info(f"Uploaded image to: {gcs_url}")
            
            return ("\n".join(gcs_urls), "\n".join(local_filenames))
            
        except Exception as e:
            logging.error(f"Error uploading images to GCS: {e}")
            raise RuntimeError(f"Failed to upload images: {e}")

class GCPStorageDownloadImage:
    """Node for downloading images from GCP Cloud Storage"""
    
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "gcs_path": ("STRING", {"default": "gs://bucket-name/path/to/image.png", "tooltip": "Full GCS path (gs://bucket/path)"}),
            }
        }
    
    RETURN_TYPES = ("IMAGE", "STRING")
    RETURN_NAMES = ("image", "filename")
    FUNCTION = "download_image"
    CATEGORY = "GCP Storage"
    
    def download_image(self, gcs_path):
        if not GCP_AVAILABLE:
            raise RuntimeError("Google Cloud Storage dependencies not available")
        
        try:
            # Parse GCS path
            if not gcs_path.startswith("gs://"):
                raise ValueError("GCS path must start with gs://")
            
            path_parts = gcs_path[5:].split("/", 1)
            bucket_name = path_parts[0]
            blob_name = path_parts[1] if len(path_parts) > 1 else ""
            
            # Download from GCS
            client = gcp_config.get_client()
            bucket = client.bucket(bucket_name)
            blob = bucket.blob(blob_name)
            
            img_bytes = blob.download_as_bytes()
            
            # Convert to PIL Image
            img = Image.open(BytesIO(img_bytes))
            if img.mode != "RGB":
                img = img.convert("RGB")
            
            # Convert to tensor
            img_array = np.array(img).astype(np.float32) / 255.0
            img_tensor = torch.from_numpy(img_array)[None,]
            
            filename = os.path.basename(blob_name)
            
            logging.info(f"Downloaded image from: {gcs_path}")
            return (img_tensor, filename)
            
        except Exception as e:
            logging.error(f"Error downloading image from GCS: {e}")
            raise RuntimeError(f"Failed to download image: {e}")

class GCPStorageUploadModel:
    """Node for uploading model files to GCP Cloud Storage"""
    
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model_path": ("STRING", {"default": "", "tooltip": "Local path to model file"}),
                "bucket_path": ("STRING", {"default": "models/", "tooltip": "Path in bucket to store model"}),
            },
            "optional": {
                "bucket_name": ("STRING", {"default": "", "tooltip": "Override default bucket name"}),
            }
        }
    
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("gcs_url",)
    FUNCTION = "upload_model"
    OUTPUT_NODE = True
    CATEGORY = "GCP Storage"
    
    def upload_model(self, model_path, bucket_path, bucket_name=""):
        if not GCP_AVAILABLE:
            raise RuntimeError("Google Cloud Storage dependencies not available")
        
        try:
            if not os.path.exists(model_path):
                raise FileNotFoundError(f"Model file not found: {model_path}")
            
            bucket = gcp_config.get_bucket() if not bucket_name else gcp_config.get_client().bucket(bucket_name)
            
            filename = os.path.basename(model_path)
            blob_name = os.path.join(bucket_path, filename).replace("\\", "/")
            
            blob = bucket.blob(blob_name)
            blob.upload_from_filename(model_path)
            
            gcs_url = f"gs://{bucket.name}/{blob_name}"
            
            logging.info(f"Uploaded model to: {gcs_url}")
            return (gcs_url,)
            
        except Exception as e:
            logging.error(f"Error uploading model to GCS: {e}")
            raise RuntimeError(f"Failed to upload model: {e}")

class GCPStorageDownloadModel:
    """Node for downloading model files from GCP Cloud Storage"""
    
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "gcs_path": ("STRING", {"default": "gs://bucket-name/models/model.safetensors", "tooltip": "Full GCS path to model"}),
                "local_path": ("STRING", {"default": "", "tooltip": "Local path to save model (empty for temp)"}),
            }
        }
    
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("local_path",)
    FUNCTION = "download_model"
    CATEGORY = "GCP Storage"
    
    def download_model(self, gcs_path, local_path=""):
        if not GCP_AVAILABLE:
            raise RuntimeError("Google Cloud Storage dependencies not available")
        
        try:
            # Parse GCS path
            if not gcs_path.startswith("gs://"):
                raise ValueError("GCS path must start with gs://")
            
            path_parts = gcs_path[5:].split("/", 1)
            bucket_name = path_parts[0]
            blob_name = path_parts[1] if len(path_parts) > 1 else ""
            
            # Determine local path
            if not local_path:
                filename = os.path.basename(blob_name)
                temp_dir = folder_paths.get_temp_directory()
                local_path = os.path.join(temp_dir, filename)
            
            # Create directory if needed
            os.makedirs(os.path.dirname(local_path), exist_ok=True)
            
            # Download from GCS
            client = gcp_config.get_client()
            bucket = client.bucket(bucket_name)
            blob = bucket.blob(blob_name)
            blob.download_to_filename(local_path)
            
            logging.info(f"Downloaded model from {gcs_path} to {local_path}")
            return (local_path,)
            
        except Exception as e:
            logging.error(f"Error downloading model from GCS: {e}")
            raise RuntimeError(f"Failed to download model: {e}")

class GCPStorageList:
    """Node for listing files in GCP Cloud Storage bucket"""
    
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "bucket_path": ("STRING", {"default": "", "tooltip": "Path prefix to filter files"}),
            },
            "optional": {
                "bucket_name": ("STRING", {"default": "", "tooltip": "Override default bucket name"}),
                "max_results": ("INT", {"default": 100, "min": 1, "max": 1000, "tooltip": "Maximum number of files to list"}),
            }
        }
    
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("file_list",)
    FUNCTION = "list_files"
    CATEGORY = "GCP Storage"
    
    def list_files(self, bucket_path, bucket_name="", max_results=100):
        if not GCP_AVAILABLE:
            raise RuntimeError("Google Cloud Storage dependencies not available")
        
        try:
            bucket = gcp_config.get_bucket() if not bucket_name else gcp_config.get_client().bucket(bucket_name)
            
            blobs = bucket.list_blobs(prefix=bucket_path, max_results=max_results)
            file_list = [f"gs://{bucket.name}/{blob.name}" for blob in blobs]
            
            logging.info(f"Listed {len(file_list)} files from bucket path: {bucket_path}")
            return ("\n".join(file_list),)
            
        except Exception as e:
            logging.error(f"Error listing files from GCS: {e}")
            raise RuntimeError(f"Failed to list files: {e}")

# Node mappings for ComfyUI
NODE_CLASS_MAPPINGS = {
    "GCPStorageUploadImage": GCPStorageUploadImage,
    "GCPStorageDownloadImage": GCPStorageDownloadImage,
    "GCPStorageUploadModel": GCPStorageUploadModel,
    "GCPStorageDownloadModel": GCPStorageDownloadModel,
    "GCPStorageList": GCPStorageList,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "GCPStorageUploadImage": "GCP Storage Upload Image",
    "GCPStorageDownloadImage": "GCP Storage Download Image", 
    "GCPStorageUploadModel": "GCP Storage Upload Model",
    "GCPStorageDownloadModel": "GCP Storage Download Model",
    "GCPStorageList": "GCP Storage List Files",
}