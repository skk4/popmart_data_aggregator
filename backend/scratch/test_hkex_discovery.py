import logging
from backend.collectors.hkex_pdf_collector import get_latest_hkex_url

logging.basicConfig(level=logging.INFO)

def test_discovery():
    stock_code = "09992"
    print(f"Testing PDF discovery for {stock_code}...")
    url = get_latest_hkex_url(stock_code)
    if url:
        print(f"SUCCESS: Found URL: {url}")
    else:
        print("FAILED: Could not find URL. Check SerpApi keys or query.")

if __name__ == "__main__":
    test_discovery()
