# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'tab_home.ui'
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
from PySide6.QtWidgets import (QApplication, QCheckBox, QGridLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSizePolicy, QSpacerItem, QVBoxLayout, QWidget)

class Ui_tab_home(object):
    def setupUi(self, tab_home):
        if not tab_home.objectName():
            tab_home.setObjectName(u"tab_home")
        self.verticalLayout_home = QVBoxLayout(tab_home)
        self.verticalLayout_home.setSpacing(14)
        self.verticalLayout_home.setObjectName(u"verticalLayout_home")
        self.verticalLayout_home.setContentsMargins(28, 20, 28, 20)
        self.label_homeTitle = QLabel(tab_home)
        self.label_homeTitle.setObjectName(u"label_homeTitle")

        self.verticalLayout_home.addWidget(self.label_homeTitle)

        self.label_homeIntro = QLabel(tab_home)
        self.label_homeIntro.setObjectName(u"label_homeIntro")
        self.label_homeIntro.setWordWrap(True)

        self.verticalLayout_home.addWidget(self.label_homeIntro)

        self.horizontalLayout_home = QHBoxLayout()
        self.horizontalLayout_home.setSpacing(18)
        self.horizontalLayout_home.setObjectName(u"horizontalLayout_home")
        self.groupBox_subject = QGroupBox(tab_home)
        self.groupBox_subject.setObjectName(u"groupBox_subject")
        self.gridLayout_subject = QGridLayout(self.groupBox_subject)
        self.gridLayout_subject.setObjectName(u"gridLayout_subject")
        self.label_animalid = QLabel(self.groupBox_subject)
        self.label_animalid.setObjectName(u"label_animalid")

        self.gridLayout_subject.addWidget(self.label_animalid, 0, 0, 1, 1)

        self.lineEdit_animalid = QLineEdit(self.groupBox_subject)
        self.lineEdit_animalid.setObjectName(u"lineEdit_animalid")
        self.lineEdit_animalid.setMinimumSize(QSize(0, 34))

        self.gridLayout_subject.addWidget(self.lineEdit_animalid, 0, 1, 1, 2)

        self.label_dataFolder = QLabel(self.groupBox_subject)
        self.label_dataFolder.setObjectName(u"label_dataFolder")

        self.gridLayout_subject.addWidget(self.label_dataFolder, 1, 0, 1, 1)

        self.lineEdit_dataFolder = QLineEdit(self.groupBox_subject)
        self.lineEdit_dataFolder.setObjectName(u"lineEdit_dataFolder")
        self.lineEdit_dataFolder.setMinimumSize(QSize(0, 30))

        self.gridLayout_subject.addWidget(self.lineEdit_dataFolder, 1, 1, 1, 1)

        self.pushButton_browseData = QPushButton(self.groupBox_subject)
        self.pushButton_browseData.setObjectName(u"pushButton_browseData")

        self.gridLayout_subject.addWidget(self.pushButton_browseData, 1, 2, 1, 1)

        self.label_rawBase = QLabel(self.groupBox_subject)
        self.label_rawBase.setObjectName(u"label_rawBase")

        self.gridLayout_subject.addWidget(self.label_rawBase, 2, 0, 1, 1)

        self.lineEdit_rawBase = QLineEdit(self.groupBox_subject)
        self.lineEdit_rawBase.setObjectName(u"lineEdit_rawBase")
        self.lineEdit_rawBase.setMinimumSize(QSize(0, 30))

        self.gridLayout_subject.addWidget(self.lineEdit_rawBase, 2, 1, 1, 1)

        self.pushButton_browse = QPushButton(self.groupBox_subject)
        self.pushButton_browse.setObjectName(u"pushButton_browse")

        self.gridLayout_subject.addWidget(self.pushButton_browse, 2, 2, 1, 1)

        self.label_atlasFolder = QLabel(self.groupBox_subject)
        self.label_atlasFolder.setObjectName(u"label_atlasFolder")

        self.gridLayout_subject.addWidget(self.label_atlasFolder, 3, 0, 1, 1)

        self.lineEdit_atlasFolder = QLineEdit(self.groupBox_subject)
        self.lineEdit_atlasFolder.setObjectName(u"lineEdit_atlasFolder")
        self.lineEdit_atlasFolder.setMinimumSize(QSize(0, 30))

        self.gridLayout_subject.addWidget(self.lineEdit_atlasFolder, 3, 1, 1, 1)

        self.pushButton_browseAtlasFolder = QPushButton(self.groupBox_subject)
        self.pushButton_browseAtlasFolder.setObjectName(u"pushButton_browseAtlasFolder")

        self.gridLayout_subject.addWidget(self.pushButton_browseAtlasFolder, 3, 2, 1, 1)

        self.label_atlasCaption = QLabel(self.groupBox_subject)
        self.label_atlasCaption.setObjectName(u"label_atlasCaption")

        self.gridLayout_subject.addWidget(self.label_atlasCaption, 4, 0, 1, 1)

        self.label_atlasName = QLabel(self.groupBox_subject)
        self.label_atlasName.setObjectName(u"label_atlasName")

        self.gridLayout_subject.addWidget(self.label_atlasName, 4, 1, 1, 1)

        self.pushButton_changeAtlas = QPushButton(self.groupBox_subject)
        self.pushButton_changeAtlas.setObjectName(u"pushButton_changeAtlas")

        self.gridLayout_subject.addWidget(self.pushButton_changeAtlas, 4, 2, 1, 1)

        self.pushButton_saveDefaults = QPushButton(self.groupBox_subject)
        self.pushButton_saveDefaults.setObjectName(u"pushButton_saveDefaults")
        self.pushButton_saveDefaults.setMinimumSize(QSize(0, 34))

        self.gridLayout_subject.addWidget(self.pushButton_saveDefaults, 5, 0, 1, 3)

        self.gridLayout_subject.setColumnStretch(1, 1)

        self.horizontalLayout_home.addWidget(self.groupBox_subject)

        self.groupBox_fetch = QGroupBox(tab_home)
        self.groupBox_fetch.setObjectName(u"groupBox_fetch")
        self.gridLayout_fetch = QGridLayout(self.groupBox_fetch)
        self.gridLayout_fetch.setObjectName(u"gridLayout_fetch")
        self.label_server = QLabel(self.groupBox_fetch)
        self.label_server.setObjectName(u"label_server")

        self.gridLayout_fetch.addWidget(self.label_server, 0, 0, 1, 1)

        self.lineEdit_server = QLineEdit(self.groupBox_fetch)
        self.lineEdit_server.setObjectName(u"lineEdit_server")
        self.lineEdit_server.setMinimumSize(QSize(0, 30))

        self.gridLayout_fetch.addWidget(self.lineEdit_server, 0, 1, 1, 2)

        self.label_password = QLabel(self.groupBox_fetch)
        self.label_password.setObjectName(u"label_password")

        self.gridLayout_fetch.addWidget(self.label_password, 1, 0, 1, 1)

        self.lineEdit_password = QLineEdit(self.groupBox_fetch)
        self.lineEdit_password.setObjectName(u"lineEdit_password")
        self.lineEdit_password.setMinimumSize(QSize(0, 30))

        self.gridLayout_fetch.addWidget(self.lineEdit_password, 1, 1, 1, 2)

        self.checkBox_bidsflag = QCheckBox(self.groupBox_fetch)
        self.checkBox_bidsflag.setObjectName(u"checkBox_bidsflag")

        self.gridLayout_fetch.addWidget(self.checkBox_bidsflag, 2, 0, 1, 1)

        self.pushButton_credentials = QPushButton(self.groupBox_fetch)
        self.pushButton_credentials.setObjectName(u"pushButton_credentials")

        self.gridLayout_fetch.addWidget(self.pushButton_credentials, 2, 1, 1, 2)

        self.pushButton_fetch = QPushButton(self.groupBox_fetch)
        self.pushButton_fetch.setObjectName(u"pushButton_fetch")
        self.pushButton_fetch.setMinimumSize(QSize(0, 48))

        self.gridLayout_fetch.addWidget(self.pushButton_fetch, 3, 0, 1, 3)

        self.pushButton_continue = QPushButton(self.groupBox_fetch)
        self.pushButton_continue.setObjectName(u"pushButton_continue")
        self.pushButton_continue.setMinimumSize(QSize(0, 40))

        self.gridLayout_fetch.addWidget(self.pushButton_continue, 4, 0, 1, 2)

        self.pushButton_re_fetch = QPushButton(self.groupBox_fetch)
        self.pushButton_re_fetch.setObjectName(u"pushButton_re_fetch")
        self.pushButton_re_fetch.setMinimumSize(QSize(0, 40))

        self.gridLayout_fetch.addWidget(self.pushButton_re_fetch, 4, 2, 1, 1)

        self.gridLayout_fetch.setColumnStretch(1, 1)
        self.gridLayout_fetch.setColumnStretch(2, 1)

        self.horizontalLayout_home.addWidget(self.groupBox_fetch)


        self.verticalLayout_home.addLayout(self.horizontalLayout_home)

        self.groupBox_overview = QGroupBox(tab_home)
        self.groupBox_overview.setObjectName(u"groupBox_overview")
        self.verticalLayout_overview = QVBoxLayout(self.groupBox_overview)
        self.verticalLayout_overview.setObjectName(u"verticalLayout_overview")
        self.label_overview = QLabel(self.groupBox_overview)
        self.label_overview.setObjectName(u"label_overview")
        self.label_overview.setTextFormat(Qt.RichText)
        self.label_overview.setAlignment(Qt.AlignLeading|Qt.AlignLeft|Qt.AlignTop)
        self.label_overview.setWordWrap(True)
        self.label_overview.setTextInteractionFlags(Qt.TextSelectableByMouse)

        self.verticalLayout_overview.addWidget(self.label_overview)


        self.verticalLayout_home.addWidget(self.groupBox_overview)

        self.verticalSpacer_home = QSpacerItem(20, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.verticalLayout_home.addItem(self.verticalSpacer_home)


        self.retranslateUi(tab_home)

        QMetaObject.connectSlotsByName(tab_home)
    # setupUi

    def retranslateUi(self, tab_home):
        self.label_homeTitle.setStyleSheet(QCoreApplication.translate("tab_home", u"font-size: 20pt; font-weight: bold;", None))
        self.label_homeTitle.setText(QCoreApplication.translate("tab_home", u"Subject & data", None))
        self.label_homeIntro.setText(QCoreApplication.translate("tab_home", u"Set the animal and folders once: every process uses them. Fetch the MRI data from the scanner server if needed, then pick a process from the bar above.", None))
        self.groupBox_subject.setTitle(QCoreApplication.translate("tab_home", u"Subject && folders", None))
        self.label_animalid.setText(QCoreApplication.translate("tab_home", u"Animal ID", None))
        self.lineEdit_animalid.setPlaceholderText(QCoreApplication.translate("tab_home", u"e.g. 12345", None))
#if QT_CONFIG(tooltip)
        self.lineEdit_animalid.setToolTip(QCoreApplication.translate("tab_home", u"Animal ID: used to fetch this subject's MRI data and to find its files (DATA/sub-<Animal ID>) in every process.", None))
#endif // QT_CONFIG(tooltip)
        self.label_dataFolder.setText(QCoreApplication.translate("tab_home", u"Data folder", None))
#if QT_CONFIG(tooltip)
        self.lineEdit_dataFolder.setToolTip(QCoreApplication.translate("tab_home", u"DATA root: each animal's data lives in <Data folder>/sub-<Animal ID>. File pickers in every process start there.", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(tooltip)
        self.pushButton_browseData.setToolTip(QCoreApplication.translate("tab_home", u"Browse for the DATA root folder.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_browseData.setText(QCoreApplication.translate("tab_home", u"Browse", None))
        self.label_rawBase.setText(QCoreApplication.translate("tab_home", u"MRI raw-data folder", None))
#if QT_CONFIG(tooltip)
        self.lineEdit_rawBase.setToolTip(QCoreApplication.translate("tab_home", u"Local base folder for raw/fetched data; combined with the Animal ID to detect whether this session was already fetched.", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(tooltip)
        self.pushButton_browse.setToolTip(QCoreApplication.translate("tab_home", u"Browse for the local raw-data base folder.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_browse.setText(QCoreApplication.translate("tab_home", u"Browse", None))
        self.label_atlasFolder.setText(QCoreApplication.translate("tab_home", u"Atlas folder", None))
#if QT_CONFIG(tooltip)
        self.lineEdit_atlasFolder.setToolTip(QCoreApplication.translate("tab_home", u"Folder holding the reference atlas files.", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(tooltip)
        self.pushButton_browseAtlasFolder.setToolTip(QCoreApplication.translate("tab_home", u"Browse for the atlas folder.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_browseAtlasFolder.setText(QCoreApplication.translate("tab_home", u"Browse", None))
        self.label_atlasCaption.setText(QCoreApplication.translate("tab_home", u"Atlas / species", None))
        self.label_atlasName.setText(QCoreApplication.translate("tab_home", u"-", None))
#if QT_CONFIG(tooltip)
        self.pushButton_changeAtlas.setToolTip(QCoreApplication.translate("tab_home", u"Pick the reference atlas / species used for visualisation and as the default for registration.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_changeAtlas.setText(QCoreApplication.translate("tab_home", u"Change\u2026", None))
#if QT_CONFIG(tooltip)
        self.pushButton_saveDefaults.setToolTip(QCoreApplication.translate("tab_home", u"Remember these folders the next time IMPLAnT starts (paths_config.json).", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_saveDefaults.setText(QCoreApplication.translate("tab_home", u"Save Folders as Defaults", None))
        self.groupBox_fetch.setTitle(QCoreApplication.translate("tab_home", u"Fetch MRI data from the scanner server", None))
        self.label_server.setText(QCoreApplication.translate("tab_home", u"Server", None))
#if QT_CONFIG(tooltip)
        self.lineEdit_server.setToolTip(QCoreApplication.translate("tab_home", u"Hostname/address of the Bruker MRI server to fetch data from.", None))
#endif // QT_CONFIG(tooltip)
        self.label_password.setText(QCoreApplication.translate("tab_home", u"Password", None))
#if QT_CONFIG(tooltip)
        self.lineEdit_password.setToolTip(QCoreApplication.translate("tab_home", u"Password for the Bruker server. Click Save Credentials to remember it on this computer.", None))
#endif // QT_CONFIG(tooltip)
#if QT_CONFIG(tooltip)
        self.checkBox_bidsflag.setToolTip(QCoreApplication.translate("tab_home", u"Convert the fetched data into BIDS format.", None))
#endif // QT_CONFIG(tooltip)
        self.checkBox_bidsflag.setText(QCoreApplication.translate("tab_home", u"Convert to BIDS", None))
#if QT_CONFIG(tooltip)
        self.pushButton_credentials.setToolTip(QCoreApplication.translate("tab_home", u"Remember the server and password on this computer (samri/bruker_info.json).", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_credentials.setText(QCoreApplication.translate("tab_home", u"Save Credentials", None))
#if QT_CONFIG(tooltip)
        self.pushButton_fetch.setToolTip(QCoreApplication.translate("tab_home", u"Download this animal's data from the Bruker server and convert it.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_fetch.setText(QCoreApplication.translate("tab_home", u"Fetch MRI Scans from MRI Server", None))
#if QT_CONFIG(tooltip)
        self.pushButton_continue.setToolTip(QCoreApplication.translate("tab_home", u"Skip fetching and continue with data already in the MRI raw-data folder (enabled once <MRI raw-data folder>/<Animal ID> exists).", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_continue.setText(QCoreApplication.translate("tab_home", u"Use Local Data (No Fetch)", None))
#if QT_CONFIG(tooltip)
        self.pushButton_re_fetch.setToolTip(QCoreApplication.translate("tab_home", u"Re-download all sessions for this animal, including ones already fetched.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_re_fetch.setText(QCoreApplication.translate("tab_home", u"Re-Fetch All Sessions", None))
        self.groupBox_overview.setTitle(QCoreApplication.translate("tab_home", u"Data for this animal", None))
        self.label_overview.setText(QCoreApplication.translate("tab_home", u"Enter an Animal ID to see its data.", None))
        pass
    # retranslateUi

