#!/usr/bin/env python3
"""
ComfyUI to GCP Storage Migration Script

This script helps migrate existing ComfyUI data from local storage to GCP Cloud Storage.
It provides options for full migration, selective migration, and rollback.
"""

import os
import sys
import json
import argparse
import logging
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

# Add current directory to path for imports
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

try:
    from gcp_storage_manager import storage_manager, enable_gcp_storage, get_storage_status
except ImportError:
    print("❌ Error: Could not import GCP storage manager")
    print("Make sure you're running this from the comfyui-gcp-storage directory")
    sys.exit(1)

def setup_logging(verbose: bool = False):
    """Setup logging configuration"""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format='%(asctime)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

def check_gsutil():
    """Check if gsutil is available"""
    try:
        subprocess.run(['gsutil', 'version'], capture_output=True, check=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False

def get_directory_size(path: str) -> int:
    """Get total size of directory in bytes"""
    total_size = 0
    for dirpath, dirnames, filenames in os.walk(path):
        for filename in filenames:
            filepath = os.path.join(dirpath, filename)
            if os.path.exists(filepath):
                total_size += os.path.getsize(filepath)
    return total_size

def format_size(size_bytes: int) -> str:
    """Format size in human readable format"""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} PB"

def list_local_directories(base_path: str) -> Dict[str, Dict]:
    """List local directories with their sizes and file counts"""
    directories = {}
    
    for dir_name in ['models', 'output', 'input', 'user', 'saved_workflows', 'temp']:
        dir_path = os.path.join(base_path, dir_name)
        if os.path.exists(dir_path):
            size = get_directory_size(dir_path)
            file_count = sum(len(files) for _, _, files in os.walk(dir_path))
            directories[dir_name] = {
                'path': dir_path,
                'size': size,
                'size_formatted': format_size(size),
                'file_count': file_count,
                'exists': True
            }
        else:
            directories[dir_name] = {
                'path': dir_path,
                'size': 0,
                'size_formatted': '0 B',
                'file_count': 0,
                'exists': False
            }
    
    return directories

def backup_directory(source: str, backup_base: str) -> str:
    """Create a backup of a directory"""
    import shutil
    import datetime
    
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    dir_name = os.path.basename(source.rstrip('/'))
    backup_path = os.path.join(backup_base, f"{dir_name}_backup_{timestamp}")
    
    logging.info(f"Creating backup: {source} -> {backup_path}")
    shutil.copytree(source, backup_path)
    return backup_path

def upload_directory_gsutil(local_path: str, gcs_path: str, parallel: bool = True) -> bool:
    """Upload directory using gsutil"""
    try:
        cmd = ['gsutil']
        if parallel:
            cmd.extend(['-m'])  # Multi-threaded
        cmd.extend(['cp', '-r', f"{local_path}/*", gcs_path])
        
        logging.info(f"Uploading {local_path} to {gcs_path}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.returncode == 0:
            logging.info(f"✅ Successfully uploaded {local_path}")
            return True
        else:
            logging.error(f"❌ Failed to upload {local_path}: {result.stderr}")
            return False
            
    except Exception as e:
        logging.error(f"❌ Error uploading {local_path}: {e}")
        return False

def download_directory_gsutil(gcs_path: str, local_path: str, parallel: bool = True) -> bool:
    """Download directory using gsutil"""
    try:
        cmd = ['gsutil']
        if parallel:
            cmd.extend(['-m'])  # Multi-threaded
        cmd.extend(['cp', '-r', f"{gcs_path}*", local_path])
        
        logging.info(f"Downloading {gcs_path} to {local_path}")
        os.makedirs(local_path, exist_ok=True)
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.returncode == 0:
            logging.info(f"✅ Successfully downloaded {gcs_path}")
            return True
        else:
            logging.error(f"❌ Failed to download {gcs_path}: {result.stderr}")
            return False
            
    except Exception as e:
        logging.error(f"❌ Error downloading {gcs_path}: {e}")
        return False

def migrate_to_cloud(base_path: str, directories: List[str], create_backup: bool = True, 
                    backup_path: Optional[str] = None) -> bool:
    """Migrate specified directories to cloud storage"""
    
    if not storage_manager.enabled:
        logging.error("❌ GCP Storage manager not enabled")
        return False
    
    bucket_name = storage_manager.bucket_name
    
    # Create backups if requested
    backups_created = []
    if create_backup:
        backup_base = backup_path or os.path.join(base_path, 'backups')
        os.makedirs(backup_base, exist_ok=True)
        
        for dir_name in directories:
            dir_path = os.path.join(base_path, dir_name)
            if os.path.exists(dir_path) and os.listdir(dir_path):
                backup_location = backup_directory(dir_path, backup_base)
                backups_created.append(backup_location)
                logging.info(f"✅ Backup created: {backup_location}")
    
    # Upload directories
    success_count = 0
    for dir_name in directories:
        dir_path = os.path.join(base_path, dir_name)
        
        if not os.path.exists(dir_path):
            logging.warning(f"⚠️ Directory {dir_path} does not exist, skipping")
            continue
        
        if not os.listdir(dir_path):
            logging.info(f"ℹ️ Directory {dir_path} is empty, skipping")
            continue
        
        # Map to GCS path
        gcs_prefix = storage_manager.get_gcs_path(dir_path)
        if not gcs_prefix:
            logging.warning(f"⚠️ No GCS mapping for {dir_path}, skipping")
            continue
        
        gcs_path = f"gs://{bucket_name}/{gcs_prefix}"
        
        # Upload using gsutil for better performance
        if upload_directory_gsutil(dir_path, gcs_path):
            success_count += 1
        else:
            logging.error(f"❌ Failed to upload {dir_name}")
    
    logging.info(f"Migration completed: {success_count}/{len(directories)} directories uploaded")
    
    if backups_created:
        logging.info("📁 Backups created:")
        for backup in backups_created:
            logging.info(f"   {backup}")
    
    return success_count == len(directories)

def download_from_cloud(base_path: str, directories: List[str], overwrite: bool = False) -> bool:
    """Download specified directories from cloud storage"""
    
    if not storage_manager.enabled:
        logging.error("❌ GCP Storage manager not enabled")
        return False
    
    bucket_name = storage_manager.bucket_name
    success_count = 0
    
    for dir_name in directories:
        dir_path = os.path.join(base_path, dir_name)
        
        # Check if local directory exists and has content
        if os.path.exists(dir_path) and os.listdir(dir_path) and not overwrite:
            logging.warning(f"⚠️ Directory {dir_path} exists and not empty. Use --overwrite to replace")
            continue
        
        # Map to GCS path
        gcs_prefix = storage_manager.get_gcs_path(dir_path)
        if not gcs_prefix:
            logging.warning(f"⚠️ No GCS mapping for {dir_path}, skipping")
            continue
        
        gcs_path = f"gs://{bucket_name}/{gcs_prefix}"
        
        # Download using gsutil
        if download_directory_gsutil(gcs_path, dir_path):
            success_count += 1
        else:
            logging.error(f"❌ Failed to download {dir_name}")
    
    logging.info(f"Download completed: {success_count}/{len(directories)} directories downloaded")
    return success_count == len(directories)

def verify_migration(base_path: str, directories: List[str]) -> bool:
    """Verify that migration was successful"""
    
    if not storage_manager.enabled:
        logging.error("❌ GCP Storage manager not enabled")
        return False
    
    bucket_name = storage_manager.bucket_name
    all_verified = True
    
    for dir_name in directories:
        dir_path = os.path.join(base_path, dir_name)
        
        if not os.path.exists(dir_path):
            logging.info(f"ℹ️ Local directory {dir_path} does not exist")
            continue
        
        gcs_prefix = storage_manager.get_gcs_path(dir_path)
        if not gcs_prefix:
            continue
        
        # Count local files
        local_files = []
        for root, dirs, files in os.walk(dir_path):
            for file in files:
                rel_path = os.path.relpath(os.path.join(root, file), dir_path)
                local_files.append(rel_path)
        
        # Count GCS files
        try:
            gcs_files = []
            blobs = storage_manager.bucket.list_blobs(prefix=gcs_prefix)
            for blob in blobs:
                if not blob.name.endswith('/'):  # Skip directories
                    rel_path = blob.name[len(gcs_prefix):]
                    gcs_files.append(rel_path)
            
            local_count = len(local_files)
            gcs_count = len(gcs_files)
            
            if local_count == gcs_count:
                logging.info(f"✅ {dir_name}: {local_count} files verified")
            else:
                logging.warning(f"⚠️ {dir_name}: Local={local_count}, GCS={gcs_count} files")
                all_verified = False
                
        except Exception as e:
            logging.error(f"❌ Error verifying {dir_name}: {e}")
            all_verified = False
    
    return all_verified

def main():
    parser = argparse.ArgumentParser(description="ComfyUI GCP Storage Migration Tool")
    parser.add_argument('--base-path', default='/home/prawegko/ComfyUI', 
                       help='Base path to ComfyUI installation')
    parser.add_argument('--verbose', '-v', action='store_true', 
                       help='Enable verbose logging')
    
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    
    # Status command
    status_parser = subparsers.add_parser('status', help='Show current status')
    
    # Migrate command
    migrate_parser = subparsers.add_parser('migrate', help='Migrate to cloud storage')
    migrate_parser.add_argument('--directories', nargs='+', 
                              choices=['models', 'output', 'input', 'user', 'saved_workflows'],
                              default=['models', 'output', 'input', 'user', 'saved_workflows'],
                              help='Directories to migrate')
    migrate_parser.add_argument('--no-backup', action='store_true', 
                              help='Skip creating backups')
    migrate_parser.add_argument('--backup-path', 
                              help='Custom backup location')
    
    # Download command
    download_parser = subparsers.add_parser('download', help='Download from cloud storage')
    download_parser.add_argument('--directories', nargs='+', 
                               choices=['models', 'output', 'input', 'user', 'saved_workflows'],
                               default=['models'],
                               help='Directories to download')
    download_parser.add_argument('--overwrite', action='store_true', 
                               help='Overwrite existing local files')
    
    # Verify command
    verify_parser = subparsers.add_parser('verify', help='Verify migration')
    verify_parser.add_argument('--directories', nargs='+', 
                             choices=['models', 'output', 'input', 'user', 'saved_workflows'],
                             default=['models', 'output', 'input', 'user', 'saved_workflows'],
                             help='Directories to verify')
    
    args = parser.parse_args()
    
    setup_logging(args.verbose)
    
    # Check prerequisites
    if not check_gsutil():
        logging.error("❌ gsutil not found. Please install Google Cloud SDK")
        return 1
    
    # Initialize storage manager
    if not storage_manager.enabled:
        logging.error("❌ GCP Storage not enabled. Please configure environment variables:")
        logging.error("   GCP_PROJECT_ID")
        logging.error("   GCP_STORAGE_BUCKET") 
        logging.error("   GOOGLE_APPLICATION_CREDENTIALS")
        return 1
    
    if args.command == 'status':
        print("\n📊 ComfyUI GCP Migration Status")
        print("=" * 50)
        
        status = get_storage_status()
        print(f"GCP Storage: {'✅ Enabled' if status['enabled'] else '❌ Disabled'}")
        if status['enabled']:
            print(f"Bucket: {status['bucket_name']}")
            print(f"Cache Directory: {status['cache_dir']}")
        
        print("\n📁 Local Directories:")
        directories = list_local_directories(args.base_path)
        
        total_size = 0
        total_files = 0
        
        for name, info in directories.items():
            if info['exists']:
                print(f"  {name:15} | {info['size_formatted']:>10} | {info['file_count']:>6} files")
                total_size += info['size']
                total_files += info['file_count']
            else:
                print(f"  {name:15} | {'N/A':>10} | {'N/A':>6}")
        
        print("-" * 50)
        print(f"  {'Total':15} | {format_size(total_size):>10} | {total_files:>6} files")
        
    elif args.command == 'migrate':
        print(f"\n🚀 Starting migration to gs://{storage_manager.bucket_name}")
        print(f"Directories: {', '.join(args.directories)}")
        
        if not args.no_backup:
            print("📦 Backups will be created")
        
        success = migrate_to_cloud(
            args.base_path, 
            args.directories,
            create_backup=not args.no_backup,
            backup_path=args.backup_path
        )
        
        if success:
            print("✅ Migration completed successfully!")
            print("\nTo enable automatic GCP storage mode:")
            print("export COMFYUI_ENABLE_GCP_STORAGE=true")
        else:
            print("❌ Migration completed with errors")
            return 1
    
    elif args.command == 'download':
        print(f"\n⬇️ Downloading from gs://{storage_manager.bucket_name}")
        print(f"Directories: {', '.join(args.directories)}")
        
        success = download_from_cloud(
            args.base_path,
            args.directories,
            overwrite=args.overwrite
        )
        
        if success:
            print("✅ Download completed successfully!")
        else:
            print("❌ Download completed with errors")
            return 1
    
    elif args.command == 'verify':
        print(f"\n🔍 Verifying migration")
        print(f"Directories: {', '.join(args.directories)}")
        
        success = verify_migration(args.base_path, args.directories)
        
        if success:
            print("✅ All directories verified successfully!")
        else:
            print("⚠️ Verification completed with warnings")
            return 1
    
    else:
        parser.print_help()
        return 1
    
    return 0

if __name__ == '__main__':
    sys.exit(main())