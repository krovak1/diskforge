"""DVD → MP4 s výběrem skutečné optické mechaniky."""
from PyQt6.QtWidgets import QInputDialog

from ..i18n import tr
from .pages_new import DvdRipPage as _DvdRipPage


class DvdRipPage(_DvdRipPage):
    def pick_drive(self):
        ds = list(self.core.drives or [])
        if not ds:
            self.toast(tr('Nebyla nalezena žádná optická mechanika.'), 'warn')
            return
        labels = []
        for d in ds:
            media = d.get('text') or tr('bez média')
            labels.append(f"{d.get('name') or d.get('dev')} ({d.get('dev')}) – {media}")
        label, ok = QInputDialog.getItem(self, tr('Vybrat mechaniku'), tr('DVD mechanika:'), labels, 0, False)
        if ok and label:
            self.source.setText(ds[labels.index(label)]['dev'])
            self.toast(tr('Mechanika vybrána. Klikněte na Načíst tituly.'), 'info')
