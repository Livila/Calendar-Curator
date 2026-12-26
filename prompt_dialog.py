import json
import sqlite3
from contextlib import closing
import worker
from PySide6.QtCore import QProcess
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QComboBox,QTextEdit,
    QPushButton,QLabel,QFileDialog,QMessageBox)
import prompts

class PromptDialog(QDialog):
    def __init__(self,parent,folder,model,command):
        super().__init__(parent)
        self.folder,self.model,self.command = folder,model,command
        self.setWindowTitle("Analysis prompt")
        self.resize(600,420)
        layout=QVBoxLayout(self)
        self.preset=QComboBox()
        self.preset.addItems(list(prompts.PRESETS)+["Custom"])
        layout.addWidget(self.preset)
        self.text=QTextEdit()
        self.text.setPlainText(prompts.read(folder))
        self.preset.setCurrentText(next((k for k,v in prompts.PRESETS.items()
                                        if v==self.text.toPlainText()),"Custom"))
        layout.addWidget(self.text)
        layout.addWidget(QLabel("The application keeps the score, description and reason format fixed."))
        self.preset.currentTextChanged.connect(self.apply_preset)
        row=QHBoxLayout()
        for label, fn in [("Reset to default",self.reset),("Test photo",self.test),
                          ("Cancel",self.reject),("Save",self.save)]:
            b=QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        layout.addLayout(row)
        self.proc=None
        self.result=QLabel("")
        self.result.setWordWrap(True)
        layout.addWidget(self.result)

    def apply_preset(self,name):
        if name in prompts.PRESETS:
            self.text.setPlainText(prompts.PRESETS[name])

    def reset(self):
        self.preset.setCurrentText("Personal Calendar")
        self.text.setPlainText(prompts.DEFAULT)

    def save(self):
        text=self.text.toPlainText().strip()
        if not text:
            self.result.setText("Enter instructions first.")
            return
        box=QMessageBox(self)
        box.setWindowTitle("Save prompt")
        box.setText("Keep existing scores and analyze new photos, or clear scores to reanalyze?")
        keep=box.addButton("Keep existing / new only",QMessageBox.AcceptRole)
        redo=box.addButton("Save and reanalyze",QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() not in (keep,redo): return
        try:
            prompts.save(self.folder, text)
            if box.clickedButton() == redo:
                with closing(worker.connect(self.folder)) as db:
                    db.execute("UPDATE photos SET score=NULL,description=NULL,reason=NULL,model=NULL")
                    db.commit()
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.result.setText(str(exc))
            return
        self.accept()

    def test(self):
        path,_=QFileDialog.getOpenFileName(self,"Choose local test photo")
        if not path: return
        if self.proc and self.proc.state()!=QProcess.NotRunning: return
        self.proc=QProcess(self)
        self.proc.finished.connect(self.finished_test)
        self.result.setText("Testing locally…")
        self.proc.start(*self.command(["--prompt-test",path,self.model,self.text.toPlainText()]))

    def finished_test(self,*args):
        try:
            result=json.loads(bytes(self.proc.readAllStandardOutput()).decode())
            self.result.setText(str(result.get("result") or result.get("error")))
        except Exception as exc:
            self.result.setText(str(exc))

    def done(self,result):
        if self.proc and self.proc.state()!=QProcess.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(1000)
        super().done(result)
