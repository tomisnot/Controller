# -*- coding: utf-8 -*-
"""
Created on Fri Dec  9 18:20:07 2016

@author: CHADOQ
"""

from PyQt5 import QtWidgets,QtCore

class AddInstrumentsWindow (QtWidgets.QWidget):
    """
    The aim of this window is to give thanks to its GUI the parameters for the 
    instruments, stored in paramInstru. The paramInstru list is a list of list,
    each sublist characterizing one instrument. The first element of the sublist
    is a key_parameter (string to recognize the instrument), the second is the
    frequency to set the instrument.
    The key_parameter is chosen in the interface thanks to a ComboBox (class 
    ComboInstru), and the frequency thanks to a LineEdit (comboInstru.leFreq).
    
    The most complicated in this program is that the user can modify the GUI.
    Each time he wants to add another instrument, a ComboInstru is added on the
    GUI, and once the ComboInstru is activated, a comboInstru.leFreq is added.
    To manage at best the adding (or removal if the user does not want to use 
    an Instrument any more), we store all the widgets in a list 
    (list_widgets_per_instru).
    
    Once we set the parameters for all the instruments, we press the OK button
    (setInstruParamButton) to send the parameters to the main ExpControl Window.
    
    If, when loading the sequence, we load a paramInstru which is not empty,
    the create_instru_window function is launched. This function can from the 
    information in paramInstru create the GUI that would give the same paramInstru.
    So this program is able to create paramInstru from the GUI, and the GUI from
    paramInstru.
    
    """
    
    # signal to tell ExpControl we have set the parameters for the instruments
    # ExpControl will then load paramInstru created in this program
    setInstruParamSignal = QtCore.pyqtSignal()
    def __init__(self,parent,tab):
        QtWidgets.QWidget.__init__(self)
        self.parent = parent
        self.indexRemoveInstrument = 0
        self.tab = tab
        

        
    def creationInterface (self):
        self.setWindowTitle("Add Instruments")
        self.layout = QtWidgets.QGridLayout()
        
        # Button to add one instrument
        self.addOneInstrumentButton = QtWidgets.QPushButton("Add one Instrument",self)
        self.addOneInstrumentButton.clicked.connect(self.addOneInstrument)
        self.layout.addWidget(self.addOneInstrumentButton,0,0)
        
        # Remove an instrument
        self.removeInstrumentLabel = QtWidgets.QLabel(self)
        self.removeInstrumentLabel.setText("Remove Instrument n°")
        self.layout.addWidget(self.removeInstrumentLabel,0,9)
        self.removeInstrumentLE = QtWidgets.QLineEdit(self)
        self.removeInstrumentLE.textChanged[str].connect(self.whichRemoveInstrument)
        self.layout.addWidget(self.removeInstrumentLE,0,10)
        self.removeInstrumentButton = QtWidgets.QPushButton("Remove",self)
        self.removeInstrumentButton.clicked.connect(self.removeInstrument)
        self.layout.addWidget(self.removeInstrumentButton,0,11)
        
        # Button to inform ExpControl we have chosen the instruments parameters        
        self.setInstruParamButton = QtWidgets.QPushButton("OK",self)
        self.setInstruParamButton.clicked.connect(self.setInstruParam)
        self.layout.addWidget(self.setInstruParamButton,0,12)
        
        # parameters for the instruments
        self.paramInstru = []
        # list_widgets_per_instru is a list of lists, each list for a specific 
        # instrument, containing all the GUI elements specific to this instrument
        self.list_widgets_per_instru = []
        # total number of instruments, 0 when we initialize the program
        self.nbInstru = 0
                    
        self.tab.setLayout(self.layout)
        
    def addOneInstrument(self):
        """
        To add one instrument on the GUI, and add an additional sublist in
        paramInstru, in which we will write the key_parameter and the frequency 
        of the added instrument.
        """
        # increase by 1 the number of instruments
        self.nbInstru += 1  
        # add an additional sublist for the instrument to paramInstru
        self.paramInstru += [[0]]

        # label for the Instrument
        # the index for the added instrument is the actual number of instruments
        self.labelInstru = QtWidgets.QLabel(self)
        self.labelInstru.setText("Instrument "+str(self.nbInstru))
        self.layout.addWidget(self.labelInstru,self.nbInstru,0)
        
        self.comboInstru = ComboInstru(parent = self,
                                       indexInstru = self.nbInstru-1)
        self.layout.addWidget(self.comboInstru,self.nbInstru,1)

        self.list_widgets_per_instru.append([self.labelInstru,self.comboInstru])
#        print(self.list_widgets_per_instru)        
        
    def whichRemoveInstrument(self,text):
        if text:
            self.indexRemoveInstrument=int(text)-1   
            
    def removeInstrument(self, index = None):
        if type(index) != int : 
            index = self.indexRemoveInstrument

        self.nbInstru-=1
        self.paramInstru.pop(index)
        self.paramInstru_memory = self.paramInstru
        
        for i in range(self.nbInstru):
            if i>=index: 
                self.activateComboInstru(i)
        
        self.list_widgets_per_instru[self.nbInstru][1].clean_layout_instru()
        for widget in reversed(self.list_widgets_per_instru[-1]):
            self.layout.removeWidget(widget)
            widget.hide()
        self.list_widgets_per_instru = self.list_widgets_per_instru[:self.nbInstru]
        
    def setInstruParam (self):

        self.setInstruParamSignal.emit()
#        print('paramInstr -----')

        print('trigger success, paramInstru: ',self.paramInstru)

        
    def create_instru_window (self):
        '''
        Create the instruments from a saved configuration
        '''
        #Remove previous instruments
        N = self.nbInstru
        for i in range(N-1,-1,-1):
            self.removeInstrument(index = i)
        
        #Get the instruments parameters from the parent
        self.paramInstru_memory = self.parent.paramInstru
        self.nbInstru_memory = len(self.paramInstru_memory)
        
        self.nbInstru = 0
        #Create instrument one per one
        for i in range(self.nbInstru_memory):
            self.addOneInstrument()
            self.activateComboInstru(i)
            
    def activateComboInstru(self,index_instru):

#        print(self.list_widgets_per_instru)
#
#        print(self.paramInstru_memory)
        
        
        widgets_to_activate = self.list_widgets_per_instru[index_instru][1]
        memory = self.paramInstru_memory[index_instru]
        
        widgets_to_activate.on_activated_comboInstru(memory[0])
        
        if memory[0] != "Delay Generator":
            widgets_to_activate.whichFreq(str(memory[1]))
        
class ComboInstru (QtWidgets.QComboBox):
    def __init__(self,parent,indexInstru):
        QtWidgets.QComboBox.__init__(self,parent)
        self.parent = parent
        self.indexInstru = indexInstru
        self.delayGeneratorWindow = None
        
        self.addItem("Choose")
        self.addItem("Blue Frequency")
        self.addItem("MW Generator 1")
        self.addItem("MW Generator 2")
        self.addItem("AWG Generator")
        self.addItem("Red Frequency")
        self.addItem("MW Carrier")
        self.addItem("Raman frequency")
        self.addItem("Raman modulation")
#        self.addItem("AWG Raman mod")
        self.addItem("Vx")
        self.addItem("Vy")
        self.addItem("Vz")
        
        self.activated[str].connect(self.on_activated_comboInstru)
        
    def on_activated_comboInstru (self,text):
        
        self.clean_layout_instru()            
        self.parent.paramInstru[self.indexInstru]=[text,[]]
           
        self.labelFreq = QtWidgets.QLabel(self)
        self.labelFreq.setText("Frequency (MHz)")
        self.parent.layout.addWidget(self.labelFreq,self.indexInstru+1,3)   
        self.parent.list_widgets_per_instru[self.indexInstru].append(self.labelFreq)
        
        self.leFreq = QtWidgets.QLineEdit(self)
        self.leFreq.textChanged[str].connect(self.whichFreq)
        self.parent.layout.addWidget(self.leFreq,self.indexInstru+1,4)
        self.parent.list_widgets_per_instru[self.indexInstru].append(self.leFreq)
        
        
    
         
        if text == "Blue Frequency":
            self.setCurrentIndex(1)
            
        if text == "MW Generator 1":
            self.setCurrentIndex(2)

        if text == "MW Generator 2":
            self.setCurrentIndex(3)
                        
        if text == "AWG Generator":
            self.setCurrentIndex(4)
            
        if text == "Red Frequency":
            self.setCurrentIndex(5)
            
        if text == "MW Carrier":
            self.setCurrentIndex(6)

        if text == "Raman frequency":
            self.setCurrentIndex(7)  
            
        if text == "Raman modulation":
            self.setCurrentIndex(8) 
            
        if text == "Vx":
            self.setCurrentIndex(9)
            
        if text == "Vy":
            self.setCurrentIndex(10)

        if text == "Vz":
            self.setCurrentIndex(11) 
            
    def whichFreq(self,text):
        if text:
            try:
                self.parent.paramInstru[self.indexInstru][1]=float(text)
                self.leFreq.setText(text)
            except:
                pass

    def clean_layout_instru(self):
        for widget in reversed(self.parent.list_widgets_per_instru[self.indexInstru][2:]):
            self.parent.layout.removeWidget(widget)
            widget.hide()
            
        self.parent.list_widgets_per_instru[self.indexInstru] = self.parent.list_widgets_per_instru[self.indexInstru][:2]
