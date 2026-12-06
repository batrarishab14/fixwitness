import pandas as pd, random, itertools, warnings
warnings.filterwarnings("ignore")
random.seed(3)
alpha=['a','B','ß','é','é','٣',' ',' ','😀','中','1','.','a','b','ab','İ','Σ']
strs=sorted({''.join(random.choice(alpha) for _ in range(random.randint(0,6))) for _ in range(3000)})
A=pd.Series(strs,dtype='string[pyarrow]'); O=pd.Series(strs,dtype=object); P=pd.Series(strs,dtype=pd.StringDtype('python'))
cases={
 'find_start':lambda x:x.str.find('a',1),'find_start_end':lambda x:x.str.find('b',1,4),'rfind_start':lambda x:x.str.rfind('a',0,3),
 'index_try':None,
 'slice_replace':lambda x:x.str.slice_replace(1,3,'ZZ'),'slice_replace_neg':lambda x:x.str.slice_replace(-2,None,'Q'),
 'strip_chars':lambda x:x.str.strip('a1 .'),'lstrip_chars':lambda x:x.str.lstrip('ab'),'rstrip_chars':lambda x:x.str.rstrip('b.'),
 'extract':lambda x:x.str.extract(r'(a)(b)?'),'findall':lambda x:x.str.findall('[ab]').map(tuple),
 'split_regex':lambda x:x.str.split(r'\s+',regex=True).map(tuple),'split_n':lambda x:x.str.split('a',n=1).map(tuple),
 'rsplit_n2':lambda x:x.str.rsplit('a',n=2).map(tuple),'split_expand':lambda x:x.str.split('a',expand=True),
 'replace_re':lambda x:x.str.replace(r'a+','-',regex=True),'replace_re_n':lambda x:x.str.replace('a','-',n=1,regex=False),
 'replace_re_flag':lambda x:x.str.replace('A','-',case=False,regex=True),'replace_case':lambda x:x.str.replace('A','-',case=False,regex=False),
 'contains_case':lambda x:x.str.contains('A',case=False,regex=False),'contains_case_re':lambda x:x.str.contains('é',case=False),
 'startswith_tuple':lambda x:x.str.startswith(('a','B')),'endswith_tuple':lambda x:x.str.endswith(('a','b')),
 'count_re':lambda x:x.str.count('a|b'),'count_lit_ab':lambda x:x.str.count('ab'),'count_overlap':lambda x:x.str.count('aa'),
 'translate':lambda x:x.str.translate({ord('a'):'XY',ord('b'):None}),
 'pad_both':lambda x:x.str.pad(7,'both','*'),'center':lambda x:x.str.center(7,'*'),'ljust':lambda x:x.str.ljust(7),'rjust':lambda x:x.str.rjust(7),
 'get_neg':lambda x:x.str.get(-1),'slice_neg_step':lambda x:x.str.slice(None,None,-1),'slice_start_neg':lambda x:x.str.slice(-3),
 'join':lambda x:x.str.join('-'),'cat_sep':lambda x:x.str.cat(sep='|'),'cat_other':lambda x:x.str.cat(x,sep='|'),
 'wrap':lambda x:x.str.wrap(3),'repeat_series':lambda x:x.str.repeat(pd.Series([0,1,2]*(len(x)//3+1)).iloc[:len(x)].values),
 'len':lambda x:x.str.len(),'zfill':lambda x:x.str.zfill(6),'removesuffix':lambda x:x.str.removesuffix('b'),
 'partition':lambda x:x.str.partition('a'),'rpartition':lambda x:x.str.rpartition('a'),
 'get_dummies':lambda x:x.str.get_dummies('a') if False else x.str.len(),
 'isalnum':lambda x:x.str.isalnum(),'isdecimal':lambda x:x.str.isdecimal(),'isnumeric':lambda x:x.str.isnumeric(),'isalpha':lambda x:x.str.isalpha(),'isspace':lambda x:x.str.isspace(),
 'casefold':lambda x:x.str.casefold(),'strip_default':lambda x:x.str.strip(),'match':lambda x:x.str.match('a'),'fullmatch':lambda x:x.str.fullmatch('a+b?'),
 'extractall':lambda x:x.str.extractall('(a)').reset_index(drop=True),
 'cmp_lt':lambda x:x<'b','sort':lambda x:x.sort_values(kind='stable').reset_index(drop=True),
 'unique':lambda x:pd.Series(x.unique()),'value_counts':lambda x:x.str.len().value_counts().sort_index(),
 'nunique_lower':lambda x:pd.Series([x.str.lower().nunique()]),'duplicated':lambda x:x.str.lower().duplicated(),
 'astype_cat':lambda x:x.astype('category').cat.codes,'factorize':lambda x:pd.Series(x.str.lower().factorize()[0]),
}
for nm,f in cases.items():
    if f is None: continue
    res={}
    for lab,x in [('arrow',A),('object',O),('pyext',P)]:
        try: r=f(x)
        except Exception as e: r='ERR '+type(e).__name__+str(e)[:50]
        if isinstance(r,(pd.Series,pd.DataFrame)): r=r.astype(object).where(r.notna(),None).values.tolist() if True else r
        res[lab]=r
    for lab in ('arrow','pyext'):
        a=res[lab];b=res['object']
        if a!=b:
            if isinstance(a,list) and isinstance(b,list) and len(a)==len(b):
                bad=[(strs[i],b[i],a[i]) for i in range(len(a)) if a[i]!=b[i]]
                print(f"DIFF {nm}[{lab}] n={len(bad)} e.g. {[tuple(ascii(z) for z in t) for t in bad[:3]]}")
            else: print(f"DIFF {nm}[{lab}]",str(a)[:100],str(b)[:100])
