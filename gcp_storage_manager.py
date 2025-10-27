"""
GCP Storage abstraction layer for ComfyUI
This module provides a transparent layer that intercepts file operations
and redirects them to Google Cloud Storage when configured.
"""

import os
import json
import logging
import tempfile
import shutil
from pathlib import Path
from typing import Optional, Dict, Any, Union
from functools import wraps

try:
    from google.cloud import storage
    from google.auth.exceptions import DefaultCredentialsError
    GCP_AVAILABLE = True
except ImportError:
    GCP_AVAILABLE = False

class GCPStorageManager:
    """Manager class for handling GCP Storage operations as a transparent overlay"""
    
    def __init__(self):
        self.enabled = False
        self.client = None
        self.bucket = None
        self.bucket_name = None
        self.cache_dir = None
        self.path_mappings = {}
        self._setup_config()
    
    def _setup_config(self):
        """Setup GCP configuration from environment variables"""
        if not GCP_AVAILABLE:
            logging.warning("Google Cloud Storage not available. Install with: pip install google-cloud-storage")
            return
        
        try:
            # Configuration from environment
            project_id = os.getenv('GCP_PROJECT_ID')
            credentials_path = os.getenv('GOOGLE_APPLICATION_CREDENTIALS')
            credentials_json = os.getenv('GCP_CREDENTIALS_JSON')
            self.bucket_name = os.getenv('GCP_STORAGE_BUCKET', 'comfyui-storage')
            
            # Enable if we have basic config
            if project_id and self.bucket_name and (credentials_path or credentials_json):
                if credentials_json:
                    credentials_info = json.loads(credentials_json)
                    from google.oauth2 import service_account
                    credentials = service_account.Credentials.from_service_account_info(credentials_info)
                    self.client = storage.Client(credentials=credentials, project=project_id)
                elif credentials_path and os.path.exists(credentials_path):
                    self.client = storage.Client.from_service_account_json(credentials_path, project=project_id)
                else:
                    self.client = storage.Client(project=project_id)
                
                self.bucket = self.client.bucket(self.bucket_name)
                self.enabled = True
                
                # Setup local cache directory
                self.cache_dir = os.path.join(tempfile.gettempdir(), 'comfyui_gcs_cache')
                os.makedirs(self.cache_dir, exist_ok=True)
                
                logging.info(f"GCP Storage Manager enabled for bucket: {self.bucket_name}")
                
                # Default path mappings for ComfyUI directories
                self.setup_default_mappings()
            else:
                logging.info("GCP Storage Manager disabled - missing configuration")
                
        except Exception as e:
            logging.error(f"Failed to initialize GCP Storage Manager: {e}")
            self.enabled = False
    
    def setup_default_mappings(self):
        """Setup default path mappings for ComfyUI directories"""
        # Go up from custom_nodes/comfyui-gcp-storage/ to ComfyUI root
        base_path = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
        
        self.path_mappings = {
            # Models
            os.path.join(base_path, "models"): "models/",
            # Outputs  
            os.path.join(base_path, "output"): "outputs/",
            # Inputs
            os.path.join(base_path, "input"): "inputs/",
            # User data
            os.path.join(base_path, "user"): "user/",
            # Saved workflows
            os.path.join(base_path, "saved_workflows"): "workflows/",
            # Temp (cache locally, don't persist)
            os.path.join(base_path, "temp"): None,  # Keep temp files local
        }
    
    def add_path_mapping(self, local_path: str, gcs_prefix: str):
        """Add a custom path mapping"""
        self.path_mappings[os.path.abspath(local_path)] = gcs_prefix
    
    def get_gcs_path(self, local_path: str) -> Optional[str]:
        """Convert local path to GCS path if mapping exists"""
        if not self.enabled:
            return None
        
        abs_path = os.path.abspath(local_path)
        
        for local_prefix, gcs_prefix in self.path_mappings.items():
            if gcs_prefix is None:  # Skip temp files
                continue
            if abs_path.startswith(local_prefix):
                relative_path = os.path.relpath(abs_path, local_prefix)
                gcs_path = f"{gcs_prefix}{relative_path}".replace("\\", "/")
                return gcs_path
        
        return None
    
    def get_cache_path(self, gcs_path: str) -> str:
        """Get local cache path for a GCS object"""
        safe_path = gcs_path.replace("/", "_").replace("\\", "_")
        return os.path.join(self.cache_dir, safe_path)
    
    def download_if_needed(self, local_path: str) -> str:
        """Download file from GCS to local cache if it doesn't exist locally"""
        if not self.enabled:
            return local_path
        
        gcs_path = self.get_gcs_path(local_path)
        if not gcs_path:
            return local_path
        
        # If local file exists and is newer than GCS, use local
        if os.path.exists(local_path):
            try:
                blob = self.bucket.blob(gcs_path)
                if blob.exists():
                    local_mtime = os.path.getmtime(local_path)
                    gcs_mtime = blob.updated.timestamp()
                    if local_mtime >= gcs_mtime:
                        return local_path
                else:
                    # File doesn't exist in GCS, use local
                    return local_path
            except Exception as e:
                logging.warning(f"Error checking GCS file {gcs_path}: {e}")
                return local_path
        
        # Download from GCS to cache
        cache_path = self.get_cache_path(gcs_path)
        try:
            blob = self.bucket.blob(gcs_path)
            if blob.exists():
                os.makedirs(os.path.dirname(cache_path), exist_ok=True)
                blob.download_to_filename(cache_path)
                logging.info(f"Downloaded {gcs_path} to cache")
                return cache_path
            else:
                # File doesn't exist in GCS, return original path
                return local_path
        except Exception as e:
            logging.error(f"Error downloading {gcs_path}: {e}")
            return local_path
    
    def upload_if_needed(self, local_path: str):
        """Upload file to GCS if mapping exists"""
        if not self.enabled:
            return
        
        if not os.path.exists(local_path):
            return
        
        gcs_path = self.get_gcs_path(local_path)
        if not gcs_path:
            return
        
        try:
            blob = self.bucket.blob(gcs_path)
            blob.upload_from_filename(local_path)
            logging.info(f"Uploaded {local_path} to {gcs_path}")
        except Exception as e:
            logging.error(f"Error uploading {local_path}: {e}")
    
    def sync_directory(self, local_dir: str, direction: str = "download"):
        """Sync entire directory with GCS"""
        if not self.enabled:
            return
        
        gcs_prefix = self.get_gcs_path(local_dir)
        if not gcs_prefix:
            return
        
        try:
            if direction == "download":
                # Download all files from GCS prefix to local directory
                blobs = self.bucket.list_blobs(prefix=gcs_prefix)
                for blob in blobs:
                    if blob.name.endswith('/'):  # Skip directories
                        continue
                    
                    relative_path = blob.name[len(gcs_prefix):]
                    local_file_path = os.path.join(local_dir, relative_path)
                    
                    os.makedirs(os.path.dirname(local_file_path), exist_ok=True)
                    blob.download_to_filename(local_file_path)
                    logging.info(f"Downloaded {blob.name} to {local_file_path}")
            
            elif direction == "upload":
                # Upload all files from local directory to GCS
                for root, dirs, files in os.walk(local_dir):
                    for file in files:
                        local_file_path = os.path.join(root, file)
                        relative_path = os.path.relpath(local_file_path, local_dir)
                        gcs_file_path = f"{gcs_prefix}{relative_path}".replace("\\", "/")
                        
                        blob = self.bucket.blob(gcs_file_path)
                        blob.upload_from_filename(local_file_path)
                        logging.info(f"Uploaded {local_file_path} to {gcs_file_path}")
                        
        except Exception as e:
            logging.error(f"Error syncing directory {local_dir}: {e}")

# Global storage manager instance
storage_manager = GCPStorageManager()

def gcp_aware_file_operation(operation_type: str):
    """Decorator to make file operations GCP-aware"""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            if operation_type == "read" and args:
                # For read operations, download file if needed
                original_path = args[0]
                actual_path = storage_manager.download_if_needed(original_path)
                args = (actual_path,) + args[1:]
            
            result = func(*args, **kwargs)
            
            if operation_type == "write" and args:
                # For write operations, upload file after operation
                storage_manager.upload_if_needed(args[0])
            
            return result
        return wrapper
    return decorator

# Helper functions for transparent file operations
def gcp_open(filename, mode='r', **kwargs):
    """GCP-aware file open"""
    if 'r' in mode:
        # For reading, download from GCS if needed
        actual_path = storage_manager.download_if_needed(filename)
        return open(actual_path, mode, **kwargs)
    else:
        # For writing, open normally and upload after
        file_obj = open(filename, mode, **kwargs)
        # Note: Upload happens when file is closed or explicitly called
        return file_obj

def gcp_copy(src, dst):
    """GCP-aware file copy"""
    # Download source if needed
    actual_src = storage_manager.download_if_needed(src)
    
    # Copy file
    result = shutil.copy2(actual_src, dst)
    
    # Upload destination if mapped
    storage_manager.upload_if_needed(dst)
    
    return result

def gcp_exists(path):
    """GCP-aware file existence check"""
    # Check local first
    if os.path.exists(path):
        return True
    
    # Check GCS if enabled
    if storage_manager.enabled:
        gcs_path = storage_manager.get_gcs_path(path)
        if gcs_path:
            try:
                blob = storage_manager.bucket.blob(gcs_path)
                return blob.exists()
            except Exception:
                pass
    
    return False

# Configuration functions
def enable_gcp_storage(bucket_name: str, project_id: Optional[str] = None, 
                      credentials_path: Optional[str] = None):
    """Enable GCP storage programmatically"""
    if project_id:
        os.environ['GCP_PROJECT_ID'] = project_id
    if credentials_path:
        os.environ['GOOGLE_APPLICATION_CREDENTIALS'] = credentials_path
    if bucket_name:
        os.environ['GCP_STORAGE_BUCKET'] = bucket_name
    
    # Reinitialize storage manager
    storage_manager._setup_config()

def disable_gcp_storage():
    """Disable GCP storage"""
    storage_manager.enabled = False

def get_storage_status():
    """Get current storage manager status"""
    return {
        "enabled": storage_manager.enabled,
        "bucket_name": storage_manager.bucket_name,
        "cache_dir": storage_manager.cache_dir,
        "path_mappings": storage_manager.path_mappings
    }