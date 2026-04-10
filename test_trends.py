from pytrends.request import TrendReq
try:
    pytrend = TrendReq(hl='en-US', tz=360)
    pytrend.build_payload(kw_list=['popmart'], timeframe='today 3-m')
    df = pytrend.interest_over_time()
    print(df.head())
    print("\nColumns:", df.columns)
except Exception as e:
    print("Error:", e)
