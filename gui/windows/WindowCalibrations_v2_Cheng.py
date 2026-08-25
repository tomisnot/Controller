# -*- coding: utf-8 -*-
"""
Created on 17/03/2023

@author: Bastien Gely and Gabriel Emperauger
"""

from PyQt5 import QtWidgets,QtCore
import os
import generalFunc

# R8 P1.2: 硬编码值提到 gui.config（环境变量可覆盖）
try:
    from gui.config import DIR_INFO_EXCHANGE as _DIR_INFO_EXCHANGE_CFG, DIR_CALIBRATIONS as _DIR_CALIBRATIONS_CFG
except Exception:  # pragma: no cover  兜底：保留原硬编码
    _DIR_INFO_EXCHANGE_CFG = 'D:/Controller_Share/InfoExchange'
    _DIR_CALIBRATIONS_CFG = "D:/Controller/Calibrations"

# DIR_INFO_EXCHANGE = 'C:/Users/CHADOQ/Desktop/InfoExchange' # communication folder between Detektor and Condetrol
# DIR_CALIBRATIONS = "C:/Users/CHADOQ/Dropbox/CHADOQ/CondeTrol/2020/Calibrations/"
# DIR_INFO_EXCHANGE = 'D:/CondeTrol/CondeTrol_Desktop/InfoExchange' # communication folder between Detektor and Condetrol
# DIR_CALIBRATIONS = "D:/CondeTrol/2020/Calibrations"
#to do
DIR_INFO_EXCHANGE = _DIR_INFO_EXCHANGE_CFG
DIR_CALIBRATIONS = _DIR_CALIBRATIONS_CFG
CHOOSE = "Choose calibration"

# R31 G2: 继承 BaseWindow
from gui.base import BaseWindow


class CalibrationWindow (BaseWindow):
    """
    The aim of this window is to be able to select some predefined calibration sequences.
    This is useful only if the experiment is launched with the "Enable autocalibrations" option.
    """

    def __init__(self,parent,tab):
        QtWidgets.QWidget.__init__(self)
        super().__init__(parent=parent, tab=tab)  # R31 G2
        self.parent = parent

#        self.indexRemoveInstrument = 0

        self.calibrationWidgets_list = []
        self.current_calib_index = 0
        self.paramsChanged = False  # Boolean telling if the parameters are different from the main parameters

        self.tab = tab


        self.creationInterface()
        
        
    def creationInterface(self):
        self.setWindowTitle("Calibrations")
        self.layout = QtWidgets.QVBoxLayout()
        self.tab.setLayout(self.layout)
        
        #==============================================================================
        #         Sublayout of top buttons Add calibration and Save
        #==============================================================================
        self.sublayout_top = QtWidgets.QGridLayout()
        self.layout.addLayout(self.sublayout_top)
        self.layout.addStretch()
        
        self.addcalibration_combobox = QtWidgets.QComboBox()
        self.addcalibration_button = QtWidgets.QPushButton("Add calibration")
        self.savecalibration_label = QtWidgets.QLabel("Folder name :")
        self.savecalibration_LE = QtWidgets.QLineEdit("newcalibration")
        self.savecalibration_button = QtWidgets.QPushButton("Save as a calibration")
        self.sublayout_top.addWidget(self.addcalibration_combobox,0,0)
        self.sublayout_top.addWidget(self.addcalibration_button,0,1)
        self.sublayout_top.addWidget(self.savecalibration_label,0,3,1,1,QtCore.Qt.AlignRight)
        self.sublayout_top.addWidget(self.savecalibration_LE,0,4)
        self.sublayout_top.addWidget(self.savecalibration_button,0,5)
        
        self.addcalibration_button.clicked.connect(self.addcalibration_button_clicked)
        self.savecalibration_button.clicked.connect(self.savecalibration_button_clicked)
        self.addcalibration_combobox.activated[str].connect(self.addcalibration_combobox_update)
        
        self.addcalibration_combobox_update()        
        
        for i in range(self.sublayout_top.columnCount()):
            self.sublayout_top.setColumnStretch(i,1)
        
                
        #==============================================================================
        #         Sublayout for calibration lines
        #==============================================================================
        self.sublayout_line = QtWidgets.QVBoxLayout()
        self.layout.addLayout(self.sublayout_line)
        self.layout.addStretch()
        
        
    
    def addcalibration_button_clicked(self):
#        dirname = QtWidgets.QFileDialog.getExistingDirectory(self, 'Load calibration',DIR_CALIBRATIONS)
#        name = dirname[len(DIR_CALIBRATIONS):]
        name = self.addcalibration_combobox.currentText()        
        if name != CHOOSE:        
            self.addcalibration(name)
        
    def addcalibration(self,name):
        calib_line = CalibrationLine(
                parent = self, 
                name = name,
                index = len(self.calibrationWidgets_list)
                )        
        self.sublayout_line.addWidget(calib_line)
        self.calibrationWidgets_list.append(calib_line)
        
    def savecalibration_button_clicked(self):
        dirname = DIR_CALIBRATIONS + self.savecalibration_LE.text()
        self.parent.saveSequence_with_folder(dirname)
        self.addcalibration_combobox_update(self.addcalibration_combobox.currentText())

    def removecalibline(self,index):
        self.calibrationWidgets_list[index].close()
        self.calibrationWidgets_list.pop(index)
        self.update_indexes()
            
    def update_indexes(self):
        for index in range(len(self.calibrationWidgets_list)):
            self.calibrationWidgets_list[index].index = index
    
    def addcalibration_combobox_update(self,text=CHOOSE):
        self.addcalibration_combobox.clear()
        self.addcalibration_combobox.addItem(CHOOSE)
        listdir = os.listdir(DIR_CALIBRATIONS)
        for i in range(len(listdir)):
            self.addcalibration_combobox.addItem(listdir[i])
            if listdir[i] == text:
                self.addcalibration_combobox.setCurrentIndex(i+1)
        
        
    
    
    def calibrationStart(self,exp_current_step):
        '''
        Save old params and initialization of calibrations 
        '''
        self.numberCalibrationsToDo = 0 # number of selected calibrations
        for i in range(len(self.calibrationWidgets_list)):
            if self.calibrationWidgets_list[i].activated_calib:
                self.numberCalibrationsToDo += 1
        print("There are "+str(self.numberCalibrationsToDo)+" calibrations to do.")
        self.counterCalibrations = 0 # label (number) of the calibration currentely running
        
        #Save old parameters 
        self.parent.saveSequence_with_folder(DIR_INFO_EXCHANGE + "/current_params_calibration")
        
        self.current_calib_index = 0        
        self.loadCalibration(exp_current_step)
        
        
                
        


    def loadCalibration(self,exp_current_step):
        '''
        Load current calibration params and tell to detektor to start the current calibration
        Call calibrationEnd when calibrationsare over
        '''
        print("coucou loadcalibration")
        if self.current_calib_index >= len(self.calibrationWidgets_list): # all calibrations are finished
            #Load main sequence
            print("coucou 2 loadcalibration")
            if self.paramsChanged:       
                self.parent.controlIterations.calibrationLabel.setText("Loading calibration sequence...")
                self.parent.controlIterations.calibrationLabel.setStyleSheet('QLabel {color: red; font: bold}')
                
                self.parent.loadall_sequence(True,DIR_INFO_EXCHANGE + "/current_params_calibration", load_calibrations=False) # loading the calibration sequence without changing the calibrations
                self.parent.parent.processEvents()
                self.paramsChanged = False
            
            self.calibrationEnd(exp_current_step)
        
        else:
            print("coucou 3 loadcalibration")
            
            if self.calibrationWidgets_list[self.current_calib_index].activated_calib: # do calibration labelled by self.current_calib_index if it is checked
                self.counterCalibrations += 1
                
                #Load main sequence
                if self.paramsChanged:   
                    self.parent.controlIterations.calibrationLabel.setText("Loading calibration sequence...")
                    self.parent.controlIterations.calibrationLabel.setStyleSheet('QLabel {color: red; font: bold}')
                    
                    self.parent.loadall_sequence(True,DIR_INFO_EXCHANGE + "/current_params_calibration", load_calibrations=False) # loading the main sequence without changing the calibrations
                    self.parent.parent.processEvents()
                    self.paramsChanged = False
                
                print("coucou 4 loadcalibration")
                #Apply params change  
                self.calibration_sequences()
                print("coucou 5 loadcalibration")
                
                
                #Stop Write Start
                self.parent.restartExperiment()
                
                self.parent.parent.processEvents()                
                
                # inform Detektor that the loading of the calibration is finished
                calib_name = self.calibrationWidgets_list[self.current_calib_index].name # name of calibration sequence which will be sent to Detektor
#                filename = DIR_INFO_EXCHANGE + '/TalkToDetektor.dat'
#                print("self.current_calib_index if before =",self.current_calib_index)                
                self.current_calib_index += 1
                
                print("calib_name = ", calib_name)
                print("self.counterCalibrations = ", self.counterCalibrations)
                print("self.numberCalibrationsToDo = ", self.numberCalibrationsToDo)
#                print("self.current_calib_index if after =",self.current_calib_index)
                
                self.parent.controlIterations.calibrationLabel.setText("Calibration "+str(self.counterCalibrations)+" / "+str(self.numberCalibrationsToDo)+ " running")
                self.parent.controlIterations.calibrationLabel.setStyleSheet('QLabel {color: green; font: bold}')
                
                
                self.parent.writeToDetektorSignal.emit("1"+"\t"+str(calib_name)+"\t"+str(self.counterCalibrations)+"\t"+str(self.numberCalibrationsToDo))
                
#                generalFunc.save(filename,[[1, calib_name, self.counterCalibrations, self.numberCalibrationsToDo]], header = None)
                        
                print("---------->>>>>>> Message 1 sent to Detektor")

            
            else: # go to next calibration
#                print("self.current_calib_index else before =",self.current_calib_index)
                self.current_calib_index += 1
#                print("self.current_calib_index else after =",self.current_calib_index)
                print("RECURSIVE CALL OF LOAD CALIBRATION")
                self.loadCalibration(exp_current_step)


    def stopCalibration(self,exp_current_step):
        '''
        Stop calibration to load the main sequence
        '''
        self.current_calib_index = 10000
        self.loadCalibration(exp_current_step)


    def calibration_sequences(self):
        '''
        this function modifies the sequence for the calibration labelled by self.current_calib_index
        '''
        self.paramsChanged = True
        self.calibrationWidgets_list[self.current_calib_index].loadcalib_button_clicked()


    def calibrationEnd(self,exp_current_step):
        '''
        Compute the change from saved main loops parameters
        Send signal of the end of calibrations to detektor
        '''
        current_step_number = int(exp_current_step) #number of the step at which we want to begin 
#        print("current_step_number = ", current_step_number)
        filename = DIR_INFO_EXCHANGE + "/current_params_calibration" + "/paramSL.txt"
        
        file = generalFunc.load_without_header(filename)[0]
        
#        start_value = float(self.parent.paramSL[0][5])
#        step_value = float(self.parent.paramSL[0][6])
#        nb_steps = self.parent.paramSL[0][7]
        
        if file[3] == "at will":
            self.parent.addLoopsWindow.comboParameter.write_list_of_values(self.parent.paramSL[0][4][current_step_number:])
#            self.parent.paramSL[0][4] = self.parent.paramSL[0][4][current_step_number:]
            
        elif file[3] == "linear scale" or file[3] == "log scale":
            if len(self.parent.paramSL[0]) >= 9:            
                initial_step_number = self.parent.paramSL[0][8]
            else:
                initial_step_number = 0
            self.parent.addLoopsWindow.comboParameter.whichInitialStep(str(initial_step_number+current_step_number))
            
            
#        elif file[3] == "linear scale":
#            if file[4] == "from left":
#                self.parent.addLoopsWindow.comboParameter.whichStartValue(str(start_value + current_step_number*step_value))                
##                self.parent.paramSL[0][5] = str(start_value + current_step_number*step_value)
#            elif file[4] == "from right":
#                self.parent.addLoopsWindow.comboParameter.whichStartValue(str(start_value - current_step_number*step_value)) 
##                self.parent.paramSL[0][5] = str(start_value - current_step_number*step_value)
#            elif file[4] == "from middle":
#                print("TO BE UPDATED")
#            self.parent.addLoopsWindow.comboParameter.whichNbStep(str(nb_steps - current_step_number))     
##            self.parent.paramSL[0][7] = nb_steps - current_step_number
#            
#        elif file[3] == "log scale":
#            if file[4] == "from left":
#                self.parent.addLoopsWindow.comboParameter.whichStartValue(str(start_value * step_value**current_step_number))   
##                self.parent.paramSL[0][5] = str(start_value * step_value**current_step_number)
#            elif file[4] == "from right":
#                self.parent.addLoopsWindow.comboParameter.whichStartValue(str(start_value / step_value**current_step_number))
##                self.parent.paramSL[0][5] = str(start_value / step_value**current_step_number)
#            elif file[4] == "from middle":
#                print("TO BE UPDATED")  
#            self.parent.addLoopsWindow.comboParameter.whichNbStep(str(nb_steps - current_step_number))    
##            self.parent.paramSL[0][7] = nb_steps - current_step_number
                    
        #Stop Write Start
        self.parent.restartExperiment()
        self.parent.parent.processEvents()
            
        
        self.parent.controlIterations.calibrationLabel.setText("No calibration running now")
        self.parent.controlIterations.calibrationLabel.setStyleSheet('QLabel {color: black; font: regular}')
        
        
        self.parent.writeToDetektorSignal.emit("2")
        
#        filename = DIR_INFO_EXCHANGE + '/TalkToDetektor.dat'
#        generalFunc.save(filename,[[2]], header = None)
        
        print("---------->>>>>>> Message 2 sent to Detektor")
        
        
    def loadtab_calibration(self, param_file):
        '''
        load the tab of selected calibrations from a file (param_file)
        '''
        if param_file:
            
            # get names of the calibrations to load
            param_value_list = []
            with open(param_file,'r') as f:
                for line in f :
                    #strip() removes the \n, split('\t') return a list whose elements where separated by a \t
                    data_line = line.strip().split('\t')
                    param_value_list.append(data_line)
            f.close()
            
            # remove previous calibrations
            for index in range(len(self.calibrationWidgets_list)-1,-1,-1):
                self.removecalibline(index)
            
            # add new calibrations            
            for index in range(len(param_value_list)):
                folder_calib = param_value_list[index][0] # name of the folder where the parameters of the calibration are saved
                activated_calib = eval(param_value_list[index][1]) # Boolean which is True if the calibration is activated, and False otherwise
                
                if os.path.isdir(DIR_CALIBRATIONS + folder_calib):
                    # add the calibration
                    self.addcalibration(folder_calib)
                    
                    # update the activation of the just-added calibration
                    added_calibrationWidget = self.calibrationWidgets_list[-1] # just-added calibration widget
                    added_calibrationWidget.activateCheckbox.setChecked(activated_calib) # modify the GUI
                    added_calibrationWidget.activateCheckbox_clicked() # update the activation from the GUI
#                    =
            
                
    def savetab_calibration(self,param_file):
        '''
        save the tab of selected calibrations in a file (param_file)
        '''
        if param_file:
            with open(param_file, 'w') as f :
                first = True
                for index in range(len(self.calibrationWidgets_list)):
                    if first:
                        f.write(self.calibrationWidgets_list[index].name) # name of the folder where the parameters of the calibration are saved
                        f.write("\t"+str(self.calibrationWidgets_list[index].activated_calib)) # Boolean which is True if the calibration is activated, and False otherwise
                        first = False
                    else:
                        f.write("\n" + self.calibrationWidgets_list[index].name) # name of the folder where the parameters of the calibration are saved
                        f.write("\t"+str(self.calibrationWidgets_list[index].activated_calib)) # Boolean which is True if the calibration is activated, and False otherwise
                
                f.close()
        
        
        
            
        
        
        



class CalibrationLine(QtWidgets.QWidget):
    
    def __init__(self,parent,name,index):
        QtWidgets.QWidget.__init__(self)
        self.parent = parent
        self.name = name
        self.index = index
        
        self.activated_calib = True
        
        self.init_interface()
        
    def init_interface(self):
        self.layout = QtWidgets.QGridLayout()
        self.setLayout(self.layout)
        
        
        self.activateCheckbox = QtWidgets.QCheckBox(self.name)
        self.activateCheckbox.setChecked(True)
        self.removecalib_button = QtWidgets.QPushButton("Remove calibration")
        self.loadcalib_button = QtWidgets.QPushButton("Load parameters")
        self.layout.addWidget(self.activateCheckbox,0,0,1,1)#,QtCore.Qt.AlignRight)
        self.layout.addWidget(self.removecalib_button,0,1)
        self.layout.addWidget(self.loadcalib_button,0,2)
        self.layout.addWidget(QtWidgets.QLabel(""),0,3,1,4)
        
        self.activateCheckbox.clicked.connect(self.activateCheckbox_clicked)
        self.removecalib_button.clicked.connect(self.removecalib_button_clicked)
        self.loadcalib_button.clicked.connect(self.loadcalib_button_clicked)
        
        for i in range(self.layout.columnCount()):
            self.layout.setColumnStretch(i,1)


    def activateCheckbox_clicked(self):
        if self.activateCheckbox.isChecked():
            self.activated_calib = True
        else:
            self.activated_calib = False

    def removecalib_button_clicked(self):
        self.parent.removecalibline(self.index)

    def loadcalib_button_clicked(self):
        dirname = DIR_CALIBRATIONS + self.name
        self.parent.parent.loadall_sequence(with_file = True,dirname_param=dirname, load_calibrations=False)  # loading the calibration sequence without changing the calibrations
























