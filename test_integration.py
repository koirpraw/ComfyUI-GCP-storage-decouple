#!/usr/bin/env python3
"""
ComfyUI GCP Storage Test Script

This script tests the GCP Storage integration to ensure everything is working correctly.
"""

import os
import sys
import tempfile
import logging
from pathlib import Path

# Add current directory to path
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

def test_imports():
    """Test that all required modules can be imported"""
    print("🧪 Testing imports...")
    
    try:
        from google.cloud import storage
        print("  ✅ google-cloud-storage")
    except ImportError as e:
        print(f"  ❌ google-cloud-storage: {e}")
        return False
    
    try:
        from gcp_storage_manager import storage_manager, get_storage_status
        print("  ✅ gcp_storage_manager")
    except ImportError as e:
        print(f"  ❌ gcp_storage_manager: {e}")
        return False
    
    try:
        from gcp_storage_nodes import NODE_CLASS_MAPPINGS
        print("  ✅ gcp_storage_nodes")
    except ImportError as e:
        print(f"  ❌ gcp_storage_nodes: {e}")
        return False
    
    return True

def test_configuration():
    """Test GCP configuration"""
    print("\n🔧 Testing configuration...")
    
    required_vars = ['GCP_PROJECT_ID', 'GCP_STORAGE_BUCKET']
    auth_vars = ['GOOGLE_APPLICATION_CREDENTIALS', 'GCP_CREDENTIALS_JSON']
    
    missing_vars = []
    
    for var in required_vars:
        if not os.getenv(var):
            missing_vars.append(var)
        else:
            print(f"  ✅ {var}: {os.getenv(var)}")
    
    # Check if at least one auth method is available
    auth_available = any(os.getenv(var) for var in auth_vars)
    if not auth_available:
        missing_vars.extend(auth_vars)
        print(f"  ❌ Authentication: Need one of {auth_vars}")
    else:
        for var in auth_vars:
            if os.getenv(var):
                print(f"  ✅ {var}: {'***' if 'JSON' in var else os.getenv(var)}")
    
    if missing_vars:
        print(f"\n❌ Missing environment variables: {missing_vars}")
        print("\nTo fix this, set the required environment variables:")
        print("export GCP_PROJECT_ID='your-project-id'")
        print("export GCP_STORAGE_BUCKET='your-bucket-name'")
        print("export GOOGLE_APPLICATION_CREDENTIALS='/path/to/service-account-key.json'")
        return False
    
    return True

def test_storage_manager():
    """Test storage manager functionality"""
    print("\n💾 Testing storage manager...")
    
    try:
        from gcp_storage_manager import storage_manager, get_storage_status
        
        status = get_storage_status()
        print(f"  Enabled: {status['enabled']}")
        print(f"  Bucket: {status['bucket_name']}")
        print(f"  Cache Dir: {status['cache_dir']}")
        
        if not status['enabled']:
            print("  ❌ Storage manager not enabled")
            return False
        
        # Test bucket connectivity
        try:
            bucket = storage_manager.bucket
            bucket.reload()  # Test connectivity
            print(f"  ✅ Connected to bucket: gs://{bucket.name}")
        except Exception as e:
            print(f"  ❌ Bucket connection failed: {e}")
            return False
        
        # Test path mapping
        test_path = "/tmp/test_file.txt"
        gcs_path = storage_manager.get_gcs_path(test_path)
        print(f"  Path mapping test: {test_path} -> {gcs_path}")
        
        return True
        
    except Exception as e:
        print(f"  ❌ Storage manager test failed: {e}")
        return False

def test_file_operations():
    """Test basic file operations"""
    print("\n📁 Testing file operations...")
    
    try:
        from gcp_storage_manager import storage_manager
        
        # Create a test file
        test_content = "ComfyUI GCP Storage Test"
        test_filename = "comfyui_test.txt"
        
        with tempfile.TemporaryDirectory() as temp_dir:
            local_file = os.path.join(temp_dir, test_filename)
            
            # Write test file
            with open(local_file, 'w') as f:
                f.write(test_content)
            print(f"  ✅ Created test file: {local_file}")
            
            # Test upload
            try:
                gcs_path = f"test/{test_filename}"
                blob = storage_manager.bucket.blob(gcs_path)
                blob.upload_from_filename(local_file)
                print(f"  ✅ Uploaded to: gs://{storage_manager.bucket_name}/{gcs_path}")
            except Exception as e:
                print(f"  ❌ Upload failed: {e}")
                return False
            
            # Test download
            try:
                download_file = os.path.join(temp_dir, f"downloaded_{test_filename}")
                blob.download_to_filename(download_file)
                
                with open(download_file, 'r') as f:
                    downloaded_content = f.read()
                
                if downloaded_content == test_content:
                    print(f"  ✅ Downloaded and verified content")
                else:
                    print(f"  ❌ Content mismatch after download")
                    return False
                    
            except Exception as e:
                print(f"  ❌ Download failed: {e}")
                return False
            
            # Cleanup
            try:
                blob.delete()
                print(f"  ✅ Cleaned up test file")
            except Exception as e:
                print(f"  ⚠️ Cleanup warning: {e}")
        
        return True
        
    except Exception as e:
        print(f"  ❌ File operations test failed: {e}")
        return False

def test_comfyui_nodes():
    """Test ComfyUI node integration"""
    print("\n🎭 Testing ComfyUI nodes...")
    
    try:
        from gcp_storage_nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS
        
        print(f"  Available nodes: {len(NODE_CLASS_MAPPINGS)}")
        for node_name, display_name in NODE_DISPLAY_NAME_MAPPINGS.items():
            print(f"    - {display_name} ({node_name})")
        
        # Test node instantiation
        try:
            upload_node = NODE_CLASS_MAPPINGS['GCPStorageUploadImage']()
            print(f"  ✅ Successfully instantiated upload node")
            
            download_node = NODE_CLASS_MAPPINGS['GCPStorageDownloadImage']()
            print(f"  ✅ Successfully instantiated download node")
            
        except Exception as e:
            print(f"  ❌ Node instantiation failed: {e}")
            return False
        
        return True
        
    except Exception as e:
        print(f"  ❌ ComfyUI nodes test failed: {e}")
        return False

def main():
    """Run all tests"""
    print("🧪 ComfyUI GCP Storage Integration Test")
    print("=" * 50)
    
    tests = [
        ("Imports", test_imports),
        ("Configuration", test_configuration),
        ("Storage Manager", test_storage_manager),
        ("File Operations", test_file_operations),
        ("ComfyUI Nodes", test_comfyui_nodes),
    ]
    
    results = []
    
    for test_name, test_func in tests:
        try:
            result = test_func()
            results.append((test_name, result))
        except Exception as e:
            print(f"\n❌ {test_name} test crashed: {e}")
            results.append((test_name, False))
    
    # Summary
    print("\n" + "=" * 50)
    print("📊 Test Results Summary")
    print("=" * 50)
    
    passed = 0
    total = len(results)
    
    for test_name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{test_name:20} | {status}")
        if result:
            passed += 1
    
    print("-" * 50)
    print(f"Tests passed: {passed}/{total}")
    
    if passed == total:
        print("\n🎉 All tests passed! GCP Storage integration is ready to use.")
        print("\nNext steps:")
        print("1. Run the migration script to upload existing data:")
        print("   ./migrate.py migrate")
        print("2. Enable automatic mode by setting:")
        print("   export COMFYUI_ENABLE_GCP_STORAGE=true")
        print("3. Restart ComfyUI")
        return 0
    else:
        print(f"\n❌ {total - passed} test(s) failed. Please fix the issues before proceeding.")
        return 1

if __name__ == '__main__':
    sys.exit(main())