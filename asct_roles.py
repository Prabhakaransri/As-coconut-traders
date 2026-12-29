"""Separate launch targets on one PC, sharing the existing shop database."""
import os
from pathlib import Path
import sys
import time

GROUPS={
    'all': (
        ('Shortcuts',('Dashboard','New Bill','Purchases','Products & Stock','Profit & Loss')),
        ('Sales & accounts',('Payments & History','Daily & Customer Sales','Customers','Customer Ledger','Account overview')),
        ('Stock & suppliers',('Purchase history','Supplier accounts','Daily Stock Register','Packing Bags')),
        ('Management',('Reports & Backup','Recycle Bin','Shop Settings')),
    ),
    'sales': (
        ('Sales',('New Bill','Payments & History','Daily & Customer Sales')),
        ('ACCOUNTS',('Customers','Customer Ledger')),
        ('MANAGEMENT',('Reports & Backup','Recycle Bin','Shop Settings')),
    ),
    'stock': (
        ('Purchasing',('Purchases','Purchase history','Supplier accounts')),
        ('INVENTORY',('Products & Stock','Daily Stock Register','Packing Bags')),
    )
}


def launch_role(module_name, override=None):
    if getattr(sys,'frozen',False):
        return {'asct_stock':'stock','asct_allinone':'all'}.get(Path(sys.executable).stem.lower(),'sales')
    requested=override or os.environ.get('ASCT_ROLE')
    if requested in GROUPS:return requested
    if module_name=='__main__':
        if '--all' in sys.argv[1:]:return 'all'
        return 'stock' if '--stock' in sys.argv[1:] else 'sales'
    return 'full'  # legacy isolated test harness, never an installed shortcut


class LocalLock:
    """Advisory one-byte lock. Released by the OS if a process crashes."""
    def __init__(self,data,key):
        self.path=data/('.asct-'+key+'.lock')
        self.file=None

    def acquire(self,timeout=0):
        f=self.path.open('a+b')
        deadline=time.monotonic()+timeout
        while True:
            try:
                if os.name=='nt':
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                self.file=f
                return True
            except OSError:
                if time.monotonic()>=deadline:
                    f.close()
                    return False
                time.sleep(.08)

    def release(self):
        if self.file:
            self.file.close()
            self.file=None


class EditorLocks:
    """Take the same two locks in combined mode as in separate editor mode."""
    def __init__(self,data,role):
        keys=('sales','stock') if role=='all' else (role,)
        self.locks=[LocalLock(data,key) for key in keys]

    def acquire(self):
        for lock in self.locks:
            if not lock.acquire():
                self.release()
                return False
        return True

    def release(self):
        for lock in reversed(self.locks):
            lock.release()
