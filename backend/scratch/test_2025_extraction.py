import logging
from backend.collectors.hkex_pdf_collector import extract_finance_from_pdf, save_hkex_finance

logging.basicConfig(level=logging.INFO)

def test_extraction():
    url = "https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0325/2026032500285.pdf"
    stock_code = "09992"
    print(f"Testing extraction from official 2025 Results PDF: {url}")
    data = extract_finance_from_pdf(url)
    if data:
        print(f"SUCCESS: Extracted data: {data}")
        save_hkex_finance(stock_code, data)
        print("Data saved to DB.")
    else:
        print("FAILED: Extraction failed.")

if __name__ == "__main__":
    test_extraction()
