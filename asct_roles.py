"""Separate launch targets on one PC, sharing the existing shop database."""
import os
from pathlib import Path
import sys
import time

GROUPS={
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
        return 'stock' if Path(sys.executable).stem.lower()=='asct_stock' else 'sales'
    requested=override or os.environ.get('ASCT_ROLE')
    if requested in GROUPS:return requested
    if module_name=='__main__':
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
