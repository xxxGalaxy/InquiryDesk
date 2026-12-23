"""Optional read-only IMAP puller. Run separately with the dashboard."""
import os, ssl, imaplib, getpass, time, re, hashlib
import workflow as w

def sync(box,folder,ident):
    ok,_=box.select(folder,readonly=True)
    if ok!='OK':raise RuntimeError('Cannot access folder')
    epoch=int(box.response('UIDVALIDITY')[1][0])
    path=w.ROOT/('cursor-'+hashlib.sha256(ident.encode()).hexdigest()[:16])
    def save(n):
        tmp=path.with_suffix('.part')
        tmp.write_text(f'{epoch} {n}')
        tmp.replace(path)
    ok,ids=box.uid('search',None,'ALL')
    if ok!='OK':raise RuntimeError()
    ids=sorted(map(int,ids[0].split()))
    if not path.exists():
        save(max(ids,default=0))
        print('监听已就绪，只拉取此后进入该文件夹的邮件。',flush=True)
        return
    version,last=map(int,path.read_text().split())
    if version!=epoch:raise ValueError('邮箱目录标识已变，请先核对文件夹再重建游标。')
    for uid in ids:
        if uid<=last:continue
        ok,meta=box.uid('fetch',str(uid),'(RFC822.SIZE)')
        if ok!='OK':raise RuntimeError()
        size=int(re.search(rb'RFC822.SIZE (\d+)',meta[0],re.I)[1])
        if size>512000:
            print('邮件过大，需在邮箱人工处理，UID',uid,flush=True)
            with (w.ROOT/'oversize.log').open('a') as f:f.write(f'{epoch} {uid}\n')
        else:
            ok,body=box.uid('fetch',str(uid),'(BODY.PEEK[])')
            if ok!='OK':raise RuntimeError()
            raw=next(x[1] for x in body if isinstance(x,tuple))
            if len(raw)!=size:raise RuntimeError()
            p=w.ROOT/'inbox'/f'{path.name}-{epoch}-{uid:012d}.eml'
            tmp=p.with_suffix('.part')
            tmp.write_bytes(raw)
            tmp.replace(p)
        save(uid)

if __name__=='__main__':
    os.umask(0o077)
    host=input('IMAP 主机名（SSL 993） ').strip()
    user=input('邮箱地址 ').strip()
    folder=input('专用英文文件夹名 [RFQ] ').strip() or 'RFQ'
    if not re.fullmatch(r'[A-Za-z0-9_-]+',folder) or folder.lower()=='inbox':
        raise SystemExit('请使用专门的询盘文件夹，不直接读取整个收件箱。')
    pw=getpass.getpass('邮箱应用专用密码（不保存） ')
    (w.ROOT/'inbox').mkdir(exist_ok=True,parents=True)
    while True:
        try:
            with imaplib.IMAP4_SSL(host,993,ssl_context=ssl.create_default_context(),timeout=25) as box:
                box.login(user,pw)
                sync(box,folder,repr((host,user,folder)))
        except imaplib.IMAP4.abort:print('连接中断，稍后重试')
        except imaplib.IMAP4.error:raise SystemExit('登录或命令失败，请检查授权方式和 IMAP 设置。')
        except (OSError,RuntimeError,StopIteration):print('读取未完成，60 秒后重试。')
        time.sleep(60)
