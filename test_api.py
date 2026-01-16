import requests
import json
import os

def test_api():
    url = "http://127.0.0.1:8000/parse"
    pdf_path = "../AccStatement/Acct Statement_9204_16012026_15.27.34.pdf"
    
    if not os.path.exists(pdf_path):
        print(f"File not found: {pdf_path}")
        return

    print(f"Uploading {pdf_path} to {url}...")
    
    files = {'file': open(pdf_path, 'rb')}
    data = {'password': '283309211'}
    
    try:
        response = requests.post(url, files=files, data=data)
        
        if response.status_code == 200:
            result = response.json()
            tx_count = len(result.get("transactions", []))
            print(f"SUCCESS: Parsed {tx_count} transactions.")
            # print(json.dumps(result, indent=2))
        else:
            print(f"FAILED: Status {response.status_code}")
            print(response.text)
            
    except Exception as e:
        print(f"ERROR: {e}")

if __name__ == "__main__":
    test_api()
