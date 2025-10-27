"""
ComfyUI GCP Cloud Storage Integration
Provides nodes for seamless integration with Google Cloud Storage
"""

import os
import logging

# Import nodes first
from .gcp_storage_nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS

# Import and initialize storage manager
try:
    from .gcp_storage_manager import storage_manager, get_storage_status
    
    # Auto-patch folder_paths if enabled via environment variable
    if os.getenv('COMFYUI_ENABLE_GCP_STORAGE', 'false').lower() in ('true', '1', 'yes'):
        from .folder_paths_patch import patch_folder_paths
        patch_folder_paths()
        logging.info("🚀 ComfyUI GCP Storage integration enabled")
        status = get_storage_status()
        if status['enabled']:
            logging.info(f"✅ Connected to GCP bucket: {status['bucket_name']}")
        else:
            logging.warning("⚠️ GCP Storage not properly configured")
    else:
        logging.info("ℹ️ ComfyUI GCP Storage nodes loaded (automatic mode disabled)")
        
except ImportError as e:
    logging.warning(f"⚠️ GCP Storage dependencies not available: {e}")
    logging.info("Install with: pip install google-cloud-storage")

except Exception as e:
    logging.error(f"❌ Failed to initialize GCP Storage: {e}")

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]