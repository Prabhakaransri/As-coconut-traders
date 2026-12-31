"""Separate, local preferences for display and paper. No write to the sales database."""
import json
import os
import tempfile
from pathlib import Path


class BillingOptions:
    def __init__(self,data,role='sales'):
        defaults=data/'language_print.json'
        self.path=data/f'language_{role}.json' if role in ('stock','owner') else defaults
        try:
            source=self.path if self.path.exists() else defaults
            saved=json.loads(source.read_text(encoding='utf-8-sig'))
        except (OSError,ValueError):
            saved={}
        if not isinstance(saved,dict):saved={}
        self.app_language='ta' if saved.get('app_language')=='ta' else 'en'
        self.bill_language='ta' if saved.get('bill_language')=='ta' else 'en'
        self.paper='A5' if saved.get('paper')=='A5' else 'A6'

        # Old installations printed in black and white, independent of the colour PDF archive.
        self.print_colour=saved.get('print_colour') is True

    def save(self,app_language,bill_language,paper,print_colour=None):
        if print_colour is None:print_colour=self.print_colour
        if not isinstance(print_colour,bool):raise ValueError('Invalid print mode.')
        if app_language not in ('en','ta') or bill_language not in ('en','ta') or paper not in ('A5','A6'):
            raise ValueError('Invalid language or paper size.')
        value=dict(app_language=app_language,bill_language=bill_language,paper=paper,print_colour=print_colour)
        with tempfile.NamedTemporaryFile(dir=self.path.parent,delete=False,mode='w',encoding='utf-8') as temp:
            tmp=Path(temp.name)
        try:
            tmp.write_text(json.dumps(value),encoding='utf-8')
            os.replace(tmp,self.path)
        finally:
            tmp.unlink(missing_ok=True)
        self.app_language,self.bill_language,self.paper=app_language,bill_language,paper
        self.print_colour=print_colour

    @property
    def suffix(self):
        return '_'+self.paper+'_'+self.bill_language.upper()
