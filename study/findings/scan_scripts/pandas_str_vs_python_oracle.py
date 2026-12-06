import pandas as pd, random, sys, unicodedata
random.seed(0)
alpha=['a','B','ß','İ','ı','é','é','ǅ','Σ','ς','٣','²','½','①',' ',' ',' ','\t','\n','​','😀','中','ǆ','ﬁ','ŉ','Ω','1','_','.']
strs=sorted({''.join(random.choice(alpha) for _ in range(random.randint(0,5))) for _ in range(1500)})
strs=[s for s in strs]
ps=pd.Series(strs,dtype='string[pyarrow]'); po=pd.Series(strs,dtype=object)
print(ps.dtype, pd.Series(strs).dtype)
meths={
 'len':(lambda s:len(s),lambda x:x.str.len()),
 'upper':(str.upper,lambda x:x.str.upper()),'lower':(str.lower,lambda x:x.str.lower()),
 'capitalize':(str.capitalize,lambda x:x.str.capitalize()),'title':(str.title,lambda x:x.str.title()),'swapcase':(str.swapcase,lambda x:x.str.swapcase()),
 'casefold':(str.casefold,lambda x:x.str.casefold()),
 'strip':(str.strip,lambda x:x.str.strip()),'lstrip':(str.lstrip,lambda x:x.str.lstrip()),'rstrip':(str.rstrip,lambda x:x.str.rstrip()),
 'isalpha':(str.isalpha,lambda x:x.str.isalpha()),'isdigit':(str.isdigit,lambda x:x.str.isdigit()),'isnumeric':(str.isnumeric,lambda x:x.str.isnumeric()),
 'isdecimal':(str.isdecimal,lambda x:x.str.isdecimal()),'isspace':(str.isspace,lambda x:x.str.isspace()),'isalnum':(str.isalnum,lambda x:x.str.isalnum()),
 'isupper':(str.isupper,lambda x:x.str.isupper()),'islower':(str.islower,lambda x:x.str.islower()),'istitle':(str.istitle,lambda x:x.str.istitle()),
 'zfill5':(lambda s:s.zfill(5),lambda x:x.str.zfill(5)),'center6':(lambda s:s.center(6),lambda x:x.str.center(6)),'ljust6':(lambda s:s.ljust(6,'*'),lambda x:x.str.ljust(6,'*')),
 'find_a':(lambda s:s.find('a'),lambda x:x.str.find('a')),'rfind_e':(lambda s:s.rfind('e'),lambda x:x.str.rfind('e')),'count_a':(lambda s:s.count('a'),lambda x:x.str.count('a')),
 'count_empty_lit':(lambda s:s.count(''),lambda x:x.str.count('')),
 'slice_1_3':(lambda s:s[1:3],lambda x:x.str.slice(1,3)),'slice_neg':(lambda s:s[-3:-1],lambda x:x.str.slice(-3,-1)),'slice_step':(lambda s:s[::2],lambda x:x.str.slice(None,None,2)),
 'get1':(lambda s:s[1] if len(s)>1 else None,lambda x:x.str.get(1)),
 'replace_lit':(lambda s:s.replace('a','XX'),lambda x:x.str.replace('a','XX',regex=False)),
 'replace_empty':(lambda s:s.replace('','-'),lambda x:x.str.replace('','-',regex=False)),
 'split_ws':(lambda s:s.split(),lambda x:x.str.split()),
 'split_a':(lambda s:s.split('a'),lambda x:x.str.split('a')),
 'rsplit_a1':(lambda s:s.rsplit('a',1),lambda x:x.str.rsplit('a',n=1)),
 'partition':(lambda s:s.partition('a'),lambda x:x.str.partition('a').apply(tuple,axis=1)),
 'startswith':(lambda s:s.startswith('a'),lambda x:x.str.startswith('a')),'endswith':(lambda s:s.endswith('é'),lambda x:x.str.endswith('é')),
 'repeat2':(lambda s:s*2,lambda x:x.str.repeat(2)),
 'normNFC':(lambda s:unicodedata.normalize('NFC',s),lambda x:x.str.normalize('NFC')),
 'normNFKC':(lambda s:unicodedata.normalize('NFKC',s),lambda x:x.str.normalize('NFKC')),
 'removeprefix':(lambda s:s.removeprefix('a'),lambda x:x.str.removeprefix('a')),
 'contains_a':(lambda s:'a' in s,lambda x:x.str.contains('a',regex=False)),
 'contains_re_dot':(lambda s:__import__('re').search('.',s) is not None,lambda x:x.str.contains('.',regex=True)),
 'match_w':(lambda s:__import__('re').match(r'\w+',s) is not None,lambda x:x.str.match(r'\w+')),
 'cat_pad':(lambda s:s.rjust(4,'0'),lambda x:x.str.pad(4,'left','0')),
}
for nm,(f,g) in meths.items():
    for lab,ser in [('arrow',ps),('object',po)]:
        try: out=g(ser)
        except Exception as e: print("ERR",nm,lab,str(e)[:80]); continue
        outl=out.tolist(); bad=[]
        for s,o in zip(strs,outl):
            ref=f(s)
            if isinstance(ref,list): ref=list(ref)
            if isinstance(ref,tuple): ref=tuple(ref)
            if isinstance(o,(list,tuple)): o=type(ref)(o) if isinstance(ref,(list,tuple)) else o
            try:
                import numpy as np
                if hasattr(o,'tolist'): o=o.tolist()
                if isinstance(o,(bool,)) or str(type(o)).find('bool')>=0: o=bool(o)
            except Exception: pass
            if o!=ref: bad.append((s,ref,o))
        if bad: print(f"DIFF {nm}[{lab}] n={len(bad)} e.g. {[(ascii(a),ascii(b),ascii(c)) for a,b,c in bad[:3]]}")
