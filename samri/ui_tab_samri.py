# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'tab_samri.ui'
##
## Created by: Qt User Interface Compiler version 6.10.0
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor,
    QFont, QFontDatabase, QGradient, QIcon,
    QImage, QKeySequence, QLinearGradient, QPainter,
    QPalette, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame,
    QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QScrollArea,
    QSizePolicy, QSpacerItem, QSpinBox, QTextEdit,
    QVBoxLayout, QWidget)

class Ui_tab_samri(object):
    def setupUi(self, tab_samri):
        if not tab_samri.objectName():
            tab_samri.setObjectName(u"tab_samri")
        tab_samri.resize(1490, 990)
        self.gridLayout = QGridLayout(tab_samri)
        self.gridLayout.setObjectName(u"gridLayout")
        self.horizontalLayout_samriHeader = QHBoxLayout()
        self.horizontalLayout_samriHeader.setObjectName(u"horizontalLayout_samriHeader")
        self.horizontalSpacer_samriHeader = QSpacerItem(40, 10, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.horizontalLayout_samriHeader.addItem(self.horizontalSpacer_samriHeader)

        self.pushButton_questionmark_samri = QPushButton(tab_samri)
        self.pushButton_questionmark_samri.setObjectName(u"pushButton_questionmark_samri")
        icon = QIcon()
        icon.addFile(u"Icons/mri/question_mark.png", QSize(), QIcon.Mode.Normal, QIcon.State.Off)
        self.pushButton_questionmark_samri.setIcon(icon)
        self.pushButton_questionmark_samri.setIconSize(QSize(32, 32))

        self.horizontalLayout_samriHeader.addWidget(self.pushButton_questionmark_samri)


        self.gridLayout.addLayout(self.horizontalLayout_samriHeader, 0, 0, 1, 2)

        self.scrollArea_samri = QScrollArea(tab_samri)
        self.scrollArea_samri.setObjectName(u"scrollArea_samri")
        self.scrollArea_samri.setFrameShape(QFrame.NoFrame)
        self.scrollArea_samri.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scrollArea_samri.setWidgetResizable(True)
        self.frame_samri = QFrame()
        self.frame_samri.setObjectName(u"frame_samri")
        self.frame_samri.setEnabled(False)
        self.frame_samri.setFrameShape(QFrame.StyledPanel)
        self.frame_samri.setFrameShadow(QFrame.Raised)
        self.gridLayout_139 = QGridLayout(self.frame_samri)
        self.gridLayout_139.setObjectName(u"gridLayout_139")
        self.gridLayout_139.setHorizontalSpacing(10)
        self.gridLayout_139.setVerticalSpacing(10)
        self.lineEdit_animalID = QLineEdit(self.frame_samri)
        self.lineEdit_animalID.setObjectName(u"lineEdit_animalID")
        self.lineEdit_animalID.setStyleSheet(u"color: #ff5c7a;")
        self.lineEdit_animalID.setReadOnly(True)

        self.gridLayout_139.addWidget(self.lineEdit_animalID, 0, 1, 1, 3)

        self.spinBox_num_threads = QSpinBox(self.frame_samri)
        self.spinBox_num_threads.setObjectName(u"spinBox_num_threads")

        self.gridLayout_139.addWidget(self.spinBox_num_threads, 3, 6, 1, 2)

        self.lineEdit_base_path = QTextEdit(self.frame_samri)
        self.lineEdit_base_path.setObjectName(u"lineEdit_base_path")
        self.lineEdit_base_path.setMinimumSize(QSize(0, 34))
        self.lineEdit_base_path.setMaximumSize(QSize(16777215, 52))

        self.gridLayout_139.addWidget(self.lineEdit_base_path, 2, 2, 1, 1)

        self.lineEdit_15 = QLineEdit(self.frame_samri)
        self.lineEdit_15.setObjectName(u"lineEdit_15")
        self.lineEdit_15.setReadOnly(True)

        self.gridLayout_139.addWidget(self.lineEdit_15, 0, 5, 1, 1)

        self.pushButton_browseAtlas = QPushButton(self.frame_samri)
        self.pushButton_browseAtlas.setObjectName(u"pushButton_browseAtlas")

        self.gridLayout_139.addWidget(self.pushButton_browseAtlas, 3, 3, 1, 1)

        self.lineEdit_11 = QLineEdit(self.frame_samri)
        self.lineEdit_11.setObjectName(u"lineEdit_11")
        self.lineEdit_11.setReadOnly(True)

        self.gridLayout_139.addWidget(self.lineEdit_11, 6, 5, 1, 1)

        self.lineEdit_17 = QLineEdit(self.frame_samri)
        self.lineEdit_17.setObjectName(u"lineEdit_17")
        self.lineEdit_17.setReadOnly(True)

        self.gridLayout_139.addWidget(self.lineEdit_17, 1, 5, 1, 1)

        self.comboBox_register_key = QComboBox(self.frame_samri)
        self.comboBox_register_key.setObjectName(u"comboBox_register_key")

        self.gridLayout_139.addWidget(self.comboBox_register_key, 2, 6, 1, 2)

        self.pushButton_browseBase = QPushButton(self.frame_samri)
        self.pushButton_browseBase.setObjectName(u"pushButton_browseBase")

        self.gridLayout_139.addWidget(self.pushButton_browseBase, 2, 3, 1, 1)

        self.frame_6 = QFrame(self.frame_samri)
        self.frame_6.setObjectName(u"frame_6")
        self.frame_6.setFrameShape(QFrame.StyledPanel)
        self.frame_6.setFrameShadow(QFrame.Raised)
        self.gridLayout_140 = QGridLayout(self.frame_6)
        self.gridLayout_140.setObjectName(u"gridLayout_140")
        self.pushButton_createMovMask = QPushButton(self.frame_6)
        self.pushButton_createMovMask.setObjectName(u"pushButton_createMovMask")
        self.pushButton_createMovMask.setStyleSheet(u"")

        self.gridLayout_140.addWidget(self.pushButton_createMovMask, 1, 0, 1, 1)

        self.pushButton_browseMov = QPushButton(self.frame_6)
        self.pushButton_browseMov.setObjectName(u"pushButton_browseMov")

        self.gridLayout_140.addWidget(self.pushButton_browseMov, 0, 0, 1, 1)


        self.gridLayout_139.addWidget(self.frame_6, 6, 7, 1, 1)

        self.lineEdit_5 = QLineEdit(self.frame_samri)
        self.lineEdit_5.setObjectName(u"lineEdit_5")
        self.lineEdit_5.setReadOnly(True)

        self.gridLayout_139.addWidget(self.lineEdit_5, 1, 1, 1, 1)

        self.pushButton_paths = QPushButton(self.frame_samri)
        self.pushButton_paths.setObjectName(u"pushButton_paths")

        self.gridLayout_139.addWidget(self.pushButton_paths, 5, 1, 1, 3)

        self.lineEdit_7 = QLineEdit(self.frame_samri)
        self.lineEdit_7.setObjectName(u"lineEdit_7")
        self.lineEdit_7.setReadOnly(True)

        self.gridLayout_139.addWidget(self.lineEdit_7, 2, 1, 1, 1)

        self.lineEdit_10 = QLineEdit(self.frame_samri)
        self.lineEdit_10.setObjectName(u"lineEdit_10")
        self.lineEdit_10.setReadOnly(True)

        self.gridLayout_139.addWidget(self.lineEdit_10, 3, 1, 1, 1)

        self.pushButton_browseBru2 = QPushButton(self.frame_samri)
        self.pushButton_browseBru2.setObjectName(u"pushButton_browseBru2")

        self.gridLayout_139.addWidget(self.pushButton_browseBru2, 1, 3, 1, 1)

        self.lineEdit_movMask = QTextEdit(self.frame_samri)
        self.lineEdit_movMask.setObjectName(u"lineEdit_movMask")
        self.lineEdit_movMask.setMinimumSize(QSize(0, 34))
        self.lineEdit_movMask.setMaximumSize(QSize(16777215, 100))
        self.lineEdit_movMask.setReadOnly(True)

        self.gridLayout_139.addWidget(self.lineEdit_movMask, 6, 6, 1, 1)

        self.lineEdit_14 = QLineEdit(self.frame_samri)
        self.lineEdit_14.setObjectName(u"lineEdit_14")
        self.lineEdit_14.setReadOnly(True)

        self.gridLayout_139.addWidget(self.lineEdit_14, 3, 5, 1, 1)

        self.comboBox_working_session = QComboBox(self.frame_samri)
        self.comboBox_working_session.setObjectName(u"comboBox_working_session")

        self.gridLayout_139.addWidget(self.comboBox_working_session, 0, 6, 1, 2)

        self.lineEdit_bru2_path = QTextEdit(self.frame_samri)
        self.lineEdit_bru2_path.setObjectName(u"lineEdit_bru2_path")
        self.lineEdit_bru2_path.setMinimumSize(QSize(0, 34))
        self.lineEdit_bru2_path.setMaximumSize(QSize(16777215, 52))

        self.gridLayout_139.addWidget(self.lineEdit_bru2_path, 1, 2, 1, 1)

        self.lineEdit_species = QLineEdit(self.frame_samri)
        self.lineEdit_species.setObjectName(u"lineEdit_species")
        self.lineEdit_species.setReadOnly(True)

        self.gridLayout_139.addWidget(self.lineEdit_species, 5, 5, 1, 1)

        self.comboBox_samriSpecies = QComboBox(self.frame_samri)
        self.comboBox_samriSpecies.setObjectName(u"comboBox_samriSpecies")

        self.gridLayout_139.addWidget(self.comboBox_samriSpecies, 5, 6, 1, 2)

        self.checkBox_mov_mask = QCheckBox(self.frame_samri)
        self.checkBox_mov_mask.setObjectName(u"checkBox_mov_mask")
        self.checkBox_mov_mask.setChecked(True)

        self.gridLayout_139.addWidget(self.checkBox_mov_mask, 4, 5, 1, 1)

        self.checkBox_atlasmask = QCheckBox(self.frame_samri)
        self.checkBox_atlasmask.setObjectName(u"checkBox_atlasmask")
        self.checkBox_atlasmask.setChecked(True)

        self.gridLayout_139.addWidget(self.checkBox_atlasmask, 4, 1, 1, 1)

        self.comboBox_tasks = QComboBox(self.frame_samri)
        self.comboBox_tasks.setObjectName(u"comboBox_tasks")

        self.gridLayout_139.addWidget(self.comboBox_tasks, 1, 6, 1, 2)

        self.lineEdit_16 = QLineEdit(self.frame_samri)
        self.lineEdit_16.setObjectName(u"lineEdit_16")
        self.lineEdit_16.setReadOnly(True)

        self.gridLayout_139.addWidget(self.lineEdit_16, 2, 5, 1, 1)

        self.lineEdit_atlas_path = QTextEdit(self.frame_samri)
        self.lineEdit_atlas_path.setObjectName(u"lineEdit_atlas_path")
        self.lineEdit_atlas_path.setMinimumSize(QSize(0, 34))
        self.lineEdit_atlas_path.setMaximumSize(QSize(16777215, 52))

        self.gridLayout_139.addWidget(self.lineEdit_atlas_path, 3, 2, 1, 1)

        self.horizontalSpacer_samriGap = QSpacerItem(30, 10, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.gridLayout_139.addItem(self.horizontalSpacer_samriGap, 0, 4, 1, 1)

        self.verticalSpacer_samriForm = QSpacerItem(10, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.gridLayout_139.addItem(self.verticalSpacer_samriForm, 7, 1, 1, 1)

        self.gridLayout_139.setColumnStretch(1, 1)
        self.gridLayout_139.setColumnStretch(2, 2)
        self.gridLayout_139.setColumnStretch(5, 1)
        self.gridLayout_139.setColumnStretch(6, 2)
        self.scrollArea_samri.setWidget(self.frame_samri)

        self.gridLayout.addWidget(self.scrollArea_samri, 1, 0, 1, 2)

        self.verticalLayout_samriLog = QVBoxLayout()
        self.verticalLayout_samriLog.setObjectName(u"verticalLayout_samriLog")
        self.lineEdit_4 = QLineEdit(tab_samri)
        self.lineEdit_4.setObjectName(u"lineEdit_4")
        self.lineEdit_4.setReadOnly(True)

        self.verticalLayout_samriLog.addWidget(self.lineEdit_4)

        self.plainTextEdit_SAMRI = QPlainTextEdit(tab_samri)
        self.plainTextEdit_SAMRI.setObjectName(u"plainTextEdit_SAMRI")
        self.plainTextEdit_SAMRI.setReadOnly(True)
        self.plainTextEdit_SAMRI.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)

        self.verticalLayout_samriLog.addWidget(self.plainTextEdit_SAMRI)


        self.gridLayout.addLayout(self.verticalLayout_samriLog, 2, 0, 1, 1)

        self.frame_samri_run = QGroupBox(tab_samri)
        self.frame_samri_run.setObjectName(u"frame_samri_run")
        self.frame_samri_run.setEnabled(False)
        self.gridLayout_samriRun = QGridLayout(self.frame_samri_run)
        self.gridLayout_samriRun.setObjectName(u"gridLayout_samriRun")
        self.label_regParams = QLabel(self.frame_samri_run)
        self.label_regParams.setObjectName(u"label_regParams")
        self.label_regParams.setWordWrap(True)

        self.gridLayout_samriRun.addWidget(self.label_regParams, 0, 0, 1, 2)

        self.checkBox_presurgery = QCheckBox(self.frame_samri_run)
        self.checkBox_presurgery.setObjectName(u"checkBox_presurgery")

        self.gridLayout_samriRun.addWidget(self.checkBox_presurgery, 1, 0, 1, 1)

        self.pushButton_regParams = QPushButton(self.frame_samri_run)
        self.pushButton_regParams.setObjectName(u"pushButton_regParams")

        self.gridLayout_samriRun.addWidget(self.pushButton_regParams, 1, 1, 1, 1)

        self.checkBox_elastic = QCheckBox(self.frame_samri_run)
        self.checkBox_elastic.setObjectName(u"checkBox_elastic")
        self.checkBox_elastic.setChecked(True)

        self.gridLayout_samriRun.addWidget(self.checkBox_elastic, 2, 0, 1, 1)

        self.pushButton_biascorrection = QPushButton(self.frame_samri_run)
        self.pushButton_biascorrection.setObjectName(u"pushButton_biascorrection")
        self.pushButton_biascorrection.setStyleSheet(u"")
        self.pushButton_biascorrection.setMinimumSize(QSize(0, 44))

        self.gridLayout_samriRun.addWidget(self.pushButton_biascorrection, 3, 0, 1, 1)

        self.pushButton_register = QPushButton(self.frame_samri_run)
        self.pushButton_register.setObjectName(u"pushButton_register")
        self.pushButton_register.setStyleSheet(u"")
        self.pushButton_register.setMinimumSize(QSize(0, 44))

        self.gridLayout_samriRun.addWidget(self.pushButton_register, 3, 1, 1, 1)

        self.gridLayout_samriRun.setColumnStretch(0, 1)
        self.gridLayout_samriRun.setColumnStretch(1, 1)

        self.gridLayout.addWidget(self.frame_samri_run, 2, 1, 1, 1)

        self.gridLayout.setRowStretch(1, 3)
        self.gridLayout.setRowStretch(2, 1)
        self.gridLayout.setColumnStretch(0, 1)
        self.gridLayout.setColumnStretch(1, 1)

        self.retranslateUi(tab_samri)

        QMetaObject.connectSlotsByName(tab_samri)
    # setupUi

    def retranslateUi(self, tab_samri):
        tab_samri.setWindowTitle(QCoreApplication.translate("tab_samri", u"Form", None))
#if QT_CONFIG(tooltip)
        self.pushButton_questionmark_samri.setToolTip(QCoreApplication.translate("tab_samri", u"Re-show the current step's instructions (fetch, then select session).", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_questionmark_samri.setText("")
        self.lineEdit_animalID.setText(QCoreApplication.translate("tab_samri", u"Animal ID", None))
#if QT_CONFIG(tooltip)
        self.spinBox_num_threads.setToolTip(QCoreApplication.translate("tab_samri", u"Number of CPU threads to use for registration (1\u20138).", None))
#endif // QT_CONFIG(tooltip)
        self.lineEdit_15.setText(QCoreApplication.translate("tab_samri", u"Working Session", None))
#if QT_CONFIG(tooltip)
        self.pushButton_browseAtlas.setToolTip(QCoreApplication.translate("tab_samri", u"Browse for the atlas folder to register against.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_browseAtlas.setText(QCoreApplication.translate("tab_samri", u"Browse", None))
        self.lineEdit_11.setText(QCoreApplication.translate("tab_samri", u"Moving Mask", None))
        self.lineEdit_17.setText(QCoreApplication.translate("tab_samri", u"Tasks", None))
#if QT_CONFIG(tooltip)
        self.comboBox_register_key.setToolTip(QCoreApplication.translate("tab_samri", u"Which scan sequence (protocol name) to use for registration.", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(tooltip)
        self.pushButton_browseBase.setToolTip(QCoreApplication.translate("tab_samri", u"Browse for the base (reference) data folder.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_browseBase.setText(QCoreApplication.translate("tab_samri", u"Browse", None))
#if QT_CONFIG(tooltip)
        self.pushButton_createMovMask.setToolTip(QCoreApplication.translate("tab_samri", u"Create a moving mask for registration by segmenting the working-session anatomical scan.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_createMovMask.setText(QCoreApplication.translate("tab_samri", u"Create \n"
" Moving  Mask", None))
#if QT_CONFIG(tooltip)
        self.pushButton_browseMov.setToolTip(QCoreApplication.translate("tab_samri", u"Browse for an existing moving-mask NIfTI file.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_browseMov.setText(QCoreApplication.translate("tab_samri", u"Browse", None))
        self.lineEdit_5.setText(QCoreApplication.translate("tab_samri", u"Bru2 path", None))
        self.pushButton_paths.setText(QCoreApplication.translate("tab_samri", u"Save  all paths", None))
        self.lineEdit_7.setText(QCoreApplication.translate("tab_samri", u"Base path", None))
        self.lineEdit_10.setText(QCoreApplication.translate("tab_samri", u"Atlas Files", None))
#if QT_CONFIG(tooltip)
        self.pushButton_browseBru2.setToolTip(QCoreApplication.translate("tab_samri", u"Browse for the raw Bruker2Bids data folder.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_browseBru2.setText(QCoreApplication.translate("tab_samri", u"Browse", None))
        self.lineEdit_14.setText(QCoreApplication.translate("tab_samri", u"Num Threads", None))
#if QT_CONFIG(tooltip)
        self.comboBox_working_session.setToolTip(QCoreApplication.translate("tab_samri", u"Which session (ses-*) of this animal to register.", None))
#endif // QT_CONFIG(tooltip)
        self.lineEdit_species.setText(QCoreApplication.translate("tab_samri", u"Atlas / Species", None))
#if QT_CONFIG(tooltip)
        self.comboBox_samriSpecies.setToolTip(QCoreApplication.translate("tab_samri", u"Which atlas/species to register this session against.", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(tooltip)
        self.checkBox_mov_mask.setToolTip(QCoreApplication.translate("tab_samri", u"Use a moving-image mask during registration; enables the mask path field and the button to create one.", None))
#endif // QT_CONFIG(tooltip)
        self.checkBox_mov_mask.setText(QCoreApplication.translate("tab_samri", u"Use moving mask", None))
#if QT_CONFIG(tooltip)
        self.checkBox_atlasmask.setToolTip(QCoreApplication.translate("tab_samri", u"Restrict the registration metric to the atlas mask region instead of the whole brain volume.", None))
#endif // QT_CONFIG(tooltip)
        self.checkBox_atlasmask.setText(QCoreApplication.translate("tab_samri", u"Use Atlas Mask", None))
#if QT_CONFIG(tooltip)
        self.comboBox_tasks.setToolTip(QCoreApplication.translate("tab_samri", u"Anatomical view/orientation (coronal, sagittal, or axial) of the acquired scan to register.", None))
#endif // QT_CONFIG(tooltip)
        self.lineEdit_16.setText(QCoreApplication.translate("tab_samri", u"Register Key", None))
        self.lineEdit_4.setText(QCoreApplication.translate("tab_samri", u"Log", None))
        self.plainTextEdit_SAMRI.setPlaceholderText(QCoreApplication.translate("tab_samri", u"Log: progress and messages from fetching, bias correction and registration appear here while they run.", None))
        self.frame_samri_run.setTitle(QCoreApplication.translate("tab_samri", u"Run", None))
#if QT_CONFIG(tooltip)
        self.label_regParams.setToolTip(QCoreApplication.translate("tab_samri", u"The ANTs registration stages that will run, in order.", None))
#endif // QT_CONFIG(tooltip)
        self.label_regParams.setText(QCoreApplication.translate("tab_samri", u"Registration stages: default", None))
#if QT_CONFIG(tooltip)
        self.checkBox_presurgery.setToolTip(QCoreApplication.translate("tab_samri", u"Mark this session as the pre-surgery scan (affects how it's registered).", None))
#endif // QT_CONFIG(tooltip)
        self.checkBox_presurgery.setText(QCoreApplication.translate("tab_samri", u"Presurgery", None))
#if QT_CONFIG(tooltip)
        self.pushButton_regParams.setToolTip(QCoreApplication.translate("tab_samri", u"Choose which ANTs registration stages run (Rigid, Affine, Elastic, ...), their order, and every parameter of each.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_regParams.setText(QCoreApplication.translate("tab_samri", u"Registration Parameters\u2026", None))
#if QT_CONFIG(tooltip)
        self.checkBox_elastic.setToolTip(QCoreApplication.translate("tab_samri", u"Use elastic (deformable) registration instead of rigid/affine.", None))
#endif // QT_CONFIG(tooltip)
        self.checkBox_elastic.setText(QCoreApplication.translate("tab_samri", u"Elastic", None))
#if QT_CONFIG(tooltip)
        self.pushButton_biascorrection.setToolTip(QCoreApplication.translate("tab_samri", u"Run bias-field correction only, without registration.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_biascorrection.setText(QCoreApplication.translate("tab_samri", u"Biascorrection ONLY", None))
#if QT_CONFIG(tooltip)
        self.pushButton_register.setToolTip(QCoreApplication.translate("tab_samri", u"Run registration using the settings configured on this tab.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_register.setText(QCoreApplication.translate("tab_samri", u"Register", None))
    # retranslateUi

