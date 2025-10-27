#!/usr/bin/env python3
"""
Selective Model Migration for ComfyUI GCP Storage
Allows migrating specific model files or patterns instead of entire directories
"""

import os
import sys
import glob
import argparse
import logging
from pathlib import Path

# Add current directory to path
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

try:
    from gcp_storage_manager import storage_manager
except ImportError:
    print("❌ Error: Could not import GCP storage manager")
    sys.exit(1)

def setup_logging(verbose: bool = False):
    """Setup logging configuration"""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format='%(asctime)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

def get_file_size(file_path: str) -> int:
    """Get file size in bytes"""
    try:
        return os.path.getsize(file_path)
    except OSError:
        return 0

def format_size(size_bytes: int) -> str:
    """Format size in human readable format"""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} PB"

def find_models_by_pattern(base_path: str, pattern: str) -> list:
    """Find model files matching a pattern"""
    models_dir = os.path.join(base_path, "models")
    
    # Search in all model subdirectories
    model_files = []
    search_patterns = [
        os.path.join(models_dir, "**", pattern),
        os.path.join(models_dir, "*", pattern),
        os.path.join(models_dir, pattern)
    ]
    
    for search_pattern in search_patterns:
        matches = glob.glob(search_pattern, recursive=True)
        for match in matches:
            if os.path.isfile(match):
                rel_path = os.path.relpath(match, base_path)
                size = get_file_size(match)
                model_files.append({
                    'path': match,
                    'relative_path': rel_path,
                    'name': os.path.basename(match),
                    'size': size,
                    'size_formatted': format_size(size)
                })
    
    # Remove duplicates and sort by size
    seen = set()
    unique_files = []
    for f in model_files:
        if f['path'] not in seen:
            seen.add(f['path'])
            unique_files.append(f)
    
    return sorted(unique_files, key=lambda x: x['size'])

def upload_file_to_gcs(local_path: str, gcs_path: str) -> bool:
    """Upload a single file to GCS"""
    try:
        if not storage_manager.enabled:
            print("❌ GCP Storage manager not enabled")
            return False
        
        blob = storage_manager.bucket.blob(gcs_path)
        blob.upload_from_filename(local_path)
        return True
    except Exception as e:
        logging.error(f"❌ Failed to upload {local_path}: {e}")
        return False

def download_file_from_gcs(gcs_path: str, local_path: str) -> bool:
    """Download a single file from GCS"""
    try:
        if not storage_manager.enabled:
            print("❌ GCP Storage manager not enabled")
            return False
        
        # Create directory if needed
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        
        blob = storage_manager.bucket.blob(gcs_path)
        if not blob.exists():
            print(f"❌ File does not exist in GCS: gs://{storage_manager.bucket_name}/{gcs_path}")
            return False
            
        blob.download_to_filename(local_path)
        return True
    except Exception as e:
        logging.error(f"❌ Failed to download {gcs_path}: {e}")
        return False

def migrate_specific_files(base_path: str, file_patterns: list, dry_run: bool = False):
    """Migrate specific files matching patterns"""
    
    if not storage_manager.enabled:
        print("❌ GCP Storage manager not enabled")
        return False
    
    bucket_name = storage_manager.bucket_name
    all_files = []
    
    # Find all matching files
    for pattern in file_patterns:
        matching_files = find_models_by_pattern(base_path, pattern)
        all_files.extend(matching_files)
    
    if not all_files:
        print("❌ No files found matching the specified patterns")
        return False
    
    # Display what will be migrated
    total_size = sum(f['size'] for f in all_files)
    print(f"\n📋 Files to migrate:")
    print("-" * 80)
    for f in all_files:
        print(f"  {f['relative_path']:50} | {f['size_formatted']:>10}")
    print("-" * 80)
    print(f"  Total: {len(all_files)} files, {format_size(total_size)}")
    print(f"  Destination: gs://{bucket_name}/")
    
    if dry_run:
        print("\n🔍 Dry run - no files will be uploaded")
        return True
    
    # Confirm migration
    response = input(f"\nProceed with uploading {len(all_files)} files? [y/N]: ")
    if response.lower() != 'y':
        print("❌ Migration cancelled")
        return False
    
    # Upload files
    success_count = 0
    for i, f in enumerate(all_files, 1):
        print(f"\n📤 [{i}/{len(all_files)}] Uploading {f['name']} ({f['size_formatted']})")
        
        # Calculate GCS path
        gcs_path = storage_manager.get_gcs_path(f['path'])
        if not gcs_path:
            print(f"  ⚠️ No GCS mapping for {f['path']}, skipping")
            continue
        
        if upload_file_to_gcs(f['path'], gcs_path):
            print(f"  ✅ Uploaded to gs://{bucket_name}/{gcs_path}")
            success_count += 1
        else:
            print(f"  ❌ Failed to upload {f['name']}")
    
    print(f"\n📊 Migration completed: {success_count}/{len(all_files)} files uploaded")
    return success_count == len(all_files)

def download_model_from_url(url: str, model_type: str, filename: str = None):
    """Download a model directly to GCS from a URL"""
    import requests
    import tempfile
    
    if not storage_manager.enabled:
        print("❌ GCP Storage manager not enabled")
        return False
    
    if not filename:
        filename = url.split('/')[-1]
        if not filename or '.' not in filename:
            filename = f"model_{hash(url)}.safetensors"
    
    print(f"🌐 Downloading {filename} from URL...")
    print(f"   Source: {url}")
    
    try:
        # Download to temporary file
        with tempfile.NamedTemporaryFile(delete=False) as temp_file:
            response = requests.get(url, stream=True)
            response.raise_for_status()
            
            total_size = int(response.headers.get('content-length', 0))
            downloaded = 0
            
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    temp_file.write(chunk)
                    downloaded += len(chunk)
                    
                    if total_size > 0:
                        percent = (downloaded / total_size) * 100
                        print(f"\r   Progress: {format_size(downloaded)}/{format_size(total_size)} ({percent:.1f}%)", end='')
            
            print()  # New line after progress
            temp_file_path = temp_file.name
        
        # Upload to GCS
        gcs_path = f"models/{model_type}/{filename}"
        print(f"📤 Uploading to gs://{storage_manager.bucket_name}/{gcs_path}")
        
        blob = storage_manager.bucket.blob(gcs_path)
        blob.upload_from_filename(temp_file_path)
        
        # Cleanup temp file
        os.unlink(temp_file_path)
        
        print(f"✅ Successfully uploaded {filename} to Cloud Storage")
        return True
        
    except Exception as e:
        print(f"❌ Failed to download/upload model: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description="Selective Model Migration for ComfyUI GCP Storage")
    parser.add_argument('--base-path', default='/home/prawegko/ComfyUI', 
                       help='Base path to ComfyUI installation')
    parser.add_argument('--verbose', '-v', action='store_true', 
                       help='Enable verbose logging')
    
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    
    # List command
    list_parser = subparsers.add_parser('list', help='List models matching patterns')
    list_parser.add_argument('patterns', nargs='+', help='File patterns to search for')
    
    # Migrate command
    migrate_parser = subparsers.add_parser('migrate', help='Migrate specific model files')
    migrate_parser.add_argument('patterns', nargs='+', help='File patterns to migrate')
    migrate_parser.add_argument('--dry-run', action='store_true', help='Show what would be migrated without uploading')
    
    # Download command
    download_parser = subparsers.add_parser('download', help='Download model from URL to GCS')
    download_parser.add_argument('url', help='URL to download from')
    download_parser.add_argument('--type', default='checkpoints', help='Model type (checkpoints, loras, etc.)')
    download_parser.add_argument('--filename', help='Custom filename (optional)')
    
    args = parser.parse_args()
    
    setup_logging(args.verbose)
    
    if not storage_manager.enabled:
        print("❌ GCP Storage not enabled. Please configure environment variables:")
        print("   GCP_PROJECT_ID")
        print("   GCP_STORAGE_BUCKET")
        print("   GOOGLE_APPLICATION_CREDENTIALS")
        return 1
    
    if args.command == 'list':
        print(f"\n🔍 Searching for models matching: {', '.join(args.patterns)}")
        all_files = []
        for pattern in args.patterns:
            matching_files = find_models_by_pattern(args.base_path, pattern)
            all_files.extend(matching_files)
        
        if not all_files:
            print("❌ No files found matching the specified patterns")
            return 1
        
        print(f"\n📋 Found {len(all_files)} matching files:")
        print("-" * 80)
        total_size = 0
        for f in all_files:
            print(f"  {f['relative_path']:50} | {f['size_formatted']:>10}")
            total_size += f['size']
        print("-" * 80)
        print(f"  Total: {format_size(total_size)}")
    
    elif args.command == 'migrate':
        success = migrate_specific_files(args.base_path, args.patterns, args.dry_run)
        return 0 if success else 1
    
    elif args.command == 'download':
        success = download_model_from_url(args.url, args.type, args.filename)
        return 0 if success else 1
    
    else:
        parser.print_help()
        return 1
    
    return 0

if __name__ == '__main__':
    sys.exit(main())