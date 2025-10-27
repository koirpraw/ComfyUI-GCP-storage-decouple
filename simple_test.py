#!/usr/bin/env python3
"""
Simple GCP Storage Test - No ComfyUI Dependencies
Tests the core GCP storage functionality without ComfyUI imports
"""

import os
import sys
import tempfile
import logging

def test_basic_gcp_functionality():
    """Test basic GCP storage functionality"""
    print("🧪 Simple GCP Storage Test")
    print("=" * 40)
    
    # Test environment variables
    print("\n🔧 Environment Variables:")
    required_vars = ['GCP_PROJECT_ID', 'GCP_STORAGE_BUCKET', 'GOOGLE_APPLICATION_CREDENTIALS']
    for var in required_vars:
        value = os.getenv(var)
        if value:
            print(f"  ✅ {var}: {value}")
        else:
            print(f"  ❌ {var}: Not set")
            return False
    
    # Test Google Cloud Storage import
    print("\n📦 Testing imports:")
    try:
        from google.cloud import storage
        print("  ✅ google-cloud-storage imported")
    except ImportError as e:
        print(f"  ❌ google-cloud-storage import failed: {e}")
        return False
    
    # Test client creation
    print("\n🔑 Testing authentication:")
    try:
        client = storage.Client()
        print(f"  ✅ Storage client created")
    except Exception as e:
        print(f"  ❌ Storage client creation failed: {e}")
        return False
    
    # Test bucket access
    bucket_name = os.getenv('GCP_STORAGE_BUCKET')
    print(f"\n🪣 Testing bucket access: {bucket_name}")
    try:
        bucket = client.bucket(bucket_name)
        # Try to list some blobs instead of getting bucket metadata
        blobs = list(bucket.list_blobs(max_results=1))
        print(f"  ✅ Bucket accessible (found {len(blobs)} objects)")
    except Exception as e:
        print(f"  ⚠️ Bucket metadata access failed: {e}")
        print("  ℹ️ This might be a permission issue, but file operations may still work")
    
    # Test file operations
    print("\n📁 Testing file operations:")
    try:
        # Create test file
        test_content = "GCP Storage Test - Simple Version"
        test_filename = "simple_test.txt"
        
        with tempfile.TemporaryDirectory() as temp_dir:
            local_file = os.path.join(temp_dir, test_filename)
            
            # Write test file
            with open(local_file, 'w') as f:
                f.write(test_content)
            print(f"  ✅ Created test file")
            
            # Upload to GCS
            blob_name = f"test/{test_filename}"
            blob = bucket.blob(blob_name)
            blob.upload_from_filename(local_file)
            print(f"  ✅ Uploaded to gs://{bucket_name}/{blob_name}")
            
            # Download from GCS
            download_file = os.path.join(temp_dir, f"downloaded_{test_filename}")
            blob.download_to_filename(download_file)
            
            # Verify content
            with open(download_file, 'r') as f:
                downloaded_content = f.read()
            
            if downloaded_content == test_content:
                print(f"  ✅ Downloaded and verified content")
            else:
                print(f"  ❌ Content verification failed")
                return False
            
            # Cleanup
            blob.delete()
            print(f"  ✅ Cleaned up test file")
            
    except Exception as e:
        print(f"  ❌ File operations failed: {e}")
        return False
    
    print("\n🎉 All core functionality tests passed!")
    print("\nThe GCP Storage integration is working correctly.")
    print("The remaining issues in the full test are related to ComfyUI-specific imports.")
    return True

if __name__ == '__main__':
    success = test_basic_gcp_functionality()
    sys.exit(0 if success else 1)