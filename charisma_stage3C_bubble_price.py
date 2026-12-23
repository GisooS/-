# -*- coding: utf-8 -*-
"""Stage 3C: does today's price bubble relate to FUTURE cumulative closing-price returns?
Read-only SQLite; trading sessions from TSETMC market calendar. No look-ahead.
"""
import csv, math, sqlite3, statistics, sys
from collections import defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parent
DB=ROOT/'fundbase.sqlite3'
MIN_PAIRS=30
MAX_HORIZON=5

def as_num(x):
    try:
        v=float(x)
        return v if math.isfinite(v) else None
    except (ValueError,TypeError):return None

def pearson(a,b):
    if len(a)<MIN_PAIRS:return None
    ma=statistics.fmean(a);mb=statistics.fmean(b)
    x=[v-ma for v in a];y=[v-mb for v in b]
    sx=sum(v*v for v in x);sy=sum(v*v for v in y)
    return sum(u*v for u,v in zip(x,y))/math.sqrt(sx*sy) if sx>1.e-14 and sy>1.e-14 else None

def rank(a):
    indices=sorted(range(len(a)),key=lambda i:a[i]);result=[0.0]*len(a);k=0
    while k<len(a):
        j=k+1
        while j<len(a) and a[indices[j]]==a[indices[k]]:j+=1
        r=(k+j+1)/2.
        for i in range(k,j):result[indices[i]]=r
        k=j
    return result

def fmt(v):return '' if v is None or not math.isfinite(v) else f'{v:.8f}'
def output(name,header,rows):
    with (ROOT/name).open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.writer(f);writer.writerow(header);writer.writerows(rows)

def main():
    if not DB.is_file():raise RuntimeError('fundbase.sqlite3 is missing in this folder. Put the files beside the LIVE dashboard database.')
    c=sqlite3.connect('file:'+DB.as_posix()+'?mode=ro',uri=True)
    try:
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required={'leveraged_funds_data','closing_prices','trading_calendar'}
        if not required<=tables:raise RuntimeError('Missing tables: '+', '.join(sorted(required-tables))+'. Run dashboard market calendar and update_prices.bat first.')
        calendar=sorted({str(r[0]) for r in c.execute('SELECT date FROM trading_calendar') if isinstance(r[0],str)})
        if len(calendar)<100:raise RuntimeError('Trading calendar has fewer than 100 sessions. Update the market calendar first.')
        lev_rows=c.execute('SELECT fund_name,date,price_bubble,duplicate_date FROM leveraged_funds_data').fetchall()
        p_rows=c.execute('SELECT fund_name,date,closing_price FROM closing_prices').fetchall()
    finally:c.close()
    funds=sorted({r[0] for r in lev_rows if r[0]})
    raw=defaultdict(dict);prices=defaultdict(dict)
    for fund,date,bubble,dup in lev_rows:
        if dup or not isinstance(date,str):continue
        b=as_num(bubble)
        if b is None or not (-100<b<100):continue
        raw[fund][date]=b
    for fund,date,price in p_rows:
        p=as_num(price)
        if not isinstance(date,str) or p is None or p<=0:continue
        prices[fund][date]=p
    results=[];cover=[];detail=[]
    for fund in funds:
        bubble=raw[fund];price=prices[fund]
        # Avoid pretending a long early run of zero bubble was measured; later 0s retained.
        nonzero=next((d for d in sorted(bubble) if abs(bubble[d])>1.e-12),None)
        clean={d:v for d,v in bubble.items() if nonzero is not None and d>=nonzero}
        common=sorted(set(clean)&set(price)&set(calendar))
        cover.append([fund,len(raw[fund]),len(clean),len(price),len(set(clean)&set(calendar)),len(set(price)&set(calendar)),len(common),
                      nonzero or '',common[0] if common else '',common[-1] if common else '',
                      'NO_PRICES' if not price else ('LOW_OVERLAP' if len(common)<MIN_PAIRS+MAX_HORIZON else 'AVAILABLE')])
        for h in range(1,MAX_HORIZON+1):
            X=[];Y=[];D=[]
            for i in range(len(calendar)-h):
                now=calendar[i];future=calendar[i+h]
                # Need all intermediate closing prices (real adjacent trading sessions) and bubble at t.
                if now not in clean or any(d not in price for d in calendar[i:i+h+1]):continue
                x=clean[now];y=100*(price[future]/price[now]-1)
                if not math.isfinite(y):continue
                X.append(x);Y.append(y);D.append(now)
                detail.append([fund,h,now,future,fmt(x),fmt(price[now]),fmt(price[future]),fmt(y)])
            r=pearson(X,Y)
            s=pearson(rank(X),rank(Y)) if len(X)>=MIN_PAIRS else None
            low=[y for x,y in zip(X,Y) if x<0];high=[y for x,y in zip(X,Y) if x>0]
            results.append([fund,h,len(X),D[0] if D else '',D[-1] if D else '',fmt(r),fmt(s),
                            fmt(statistics.fmean(Y)) if Y else '',fmt(statistics.fmean(low)) if low else '',len(low),
                            fmt(statistics.fmean(high)) if high else '',len(high),
                            'EXPLORATORY_ONLY' if r is not None else 'INSUFFICIENT_VALID_PAIRS',
                            'CUMULATIVE_CLOSE_TO_CLOSE_RETURN_PERCENT',
                            'BUBBLE_LEVEL_AT_T_IN_PERCENT',
                            'PUBLICATION_TIME_UNVERIFIED'])
    output('stage3C_bubble_to_future_price.csv',
           ['fund_name','horizon_trading_sessions','n_pairs','first_predictor_date','last_predictor_date',
            'pearson_r','spearman_r','mean_future_return_pct','mean_future_return_when_negative_bubble_pct','n_negative_bubble',
            'mean_future_return_when_positive_bubble_pct','n_positive_bubble','status','outcome_definition','predictor_definition','timing_status'],results)
    output('stage3C_data_coverage.csv',
           ['fund_name','valid_source_bubble_dates','after_initial_zero_exclusion','saved_price_dates',
            'bubble_dates_on_market_calendar','price_dates_on_market_calendar','common_valid_dates',
            'first_nonzero_bubble_date','first_common_date','last_common_date','status'],cover)
    output('stage3C_observations.csv',
           ['fund_name','horizon_trading_sessions','predictor_date','future_date','bubble_pct_t',
            'price_t','price_future','future_return_pct'],detail)
    print('Stage 3C completed — bubble at t vs cumulative price return over the next 1–5 trading sessions.')
    for row in results:
        if row[1]==1:print(f'  {row[0]}: n={row[2]} r={row[5] or "N/A"} status={row[12]}')
    if not any(row[12]=='EXPLORATORY_ONLY' for row in results):
        print('\nNO USABLE RESULTS. Inspect stage3C_data_coverage.csv. Run update_prices.bat in your dashboard folder if prices are missing.')
    print('\nWARNING: descriptive correlations only; publication timing, market controls and out-of-sample predictive performance NOT yet established.')
    return 0
if __name__=='__main__':
    try:sys.exit(main())
    except Exception as exc:print('ERROR:',type(exc).__name__+':',exc);sys.exit(1)
