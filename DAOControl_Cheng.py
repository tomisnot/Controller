# -*- coding: utf-8 -*-
"""
Created on Mon Nov 21 11:35:21 2016

@author: CHADOQ
"""


# from PyQt5 import QtGui
from PyQt5 import QtWidgets, QtCore

import numpy as np
import DOPanel_Cheng as DOPanel
import AOPanel_Cheng as AOPanel


class ControlDAO(QtWidgets.QWidget) :
    '''
    Contains the two panels to control the digital and analogic outputs.
    Allows to add or remove some columns. The two panels, PanelAO and PanelDO
    are defined in seperate modules, respectively AOPanel and DOPanel
    '''
    
    def __init__(self,parent,labelActionDOChart,labelStepDAOChart,timeInstructionDO,\
                invertDOChart,labelActionAOChart,timeInstructionAO,nbChannelsAO,\
                nbChannelsDO,nbSteps, tab) :
                    
        QtWidgets.QWidget.__init__(self,parent)
        self.parent = parent
        
        #DAO informations
        self.labelActionDOChart = labelActionDOChart
        self.labelStepDAOChart = labelStepDAOChart
        self.timeInstructionDO = timeInstructionDO
        self.invertDOChart = invertDOChart
        self.nbChannelsDO = nbChannelsDO
        self.labelActionAOChart = labelActionAOChart
        self.timeInstructionAO = timeInstructionAO
        self.nbChannelsAO = nbChannelsAO
        self.nbSteps = nbSteps
        
        #Tab where to put the DAO controls
        self.tab = tab
        
        #This compteur allows to know if panels have already been edited
        self.compteurEdition = 0
        self.creationInterface()

    def creationInterface(self):
        self.layout = QtWidgets.QHBoxLayout()
        sublayout = QtWidgets.QVBoxLayout()
        
        #To edit a new empty panel with a defined number of steps        
        subsublayout1 = QtWidgets.QHBoxLayout()
        self.labelStep = QtWidgets.QLabel(self)
        self.labelStep.setText("Nb Steps")
        subsublayout1.addWidget(self.labelStep)
        self.leStep = QtWidgets.QLineEdit(self)
        self.leStep.setText(str(self.nbSteps))
        self.leStep.textChanged[str].connect(self.onChanged)
        subsublayout1.addWidget(self.leStep)
        self.editPanelButton = QtWidgets.QPushButton("Edit",self)
        self.editPanelButton.clicked.connect(self.editPanelEmpty)
        
        #To remove or add steps        
        subsublayout2 = QtWidgets.QHBoxLayout()
        self.labelStepAR = QtWidgets.QLabel(self)
        self.labelStepAR.setText("Add/Remove step nb")
        subsublayout2.addWidget(self.labelStepAR)
        self.leStepAR = QtWidgets.QLineEdit(self)
        self.leStepAR.setText("")
        self.leStepAR.textChanged[str].connect(self.whichStep)
        subsublayout2.addWidget(self.leStepAR)
        
        subsublayout3 = QtWidgets.QHBoxLayout()
        self.AddStepButton = QtWidgets.QPushButton("Add",self)
        self.AddStepButton.clicked.connect(self.addStep)
        subsublayout3.addWidget(self.AddStepButton)
        self.RemoveStepButton = QtWidgets.QPushButton("Remove",self)
        self.RemoveStepButton.clicked.connect(self.removeStep)
        subsublayout3.addWidget(self.RemoveStepButton)
        
        #Layout management
        sublayout.addLayout(subsublayout1)
        sublayout.addWidget(self.editPanelButton)
        sublayout.addStretch()
        sublayout.addLayout(subsublayout2)
        sublayout.addLayout(subsublayout3)
        sublayout.addStretch()
        self.layout.addLayout(sublayout)
        self.layout.addStretch()
        
        self.sublayoutPanel = QtWidgets.QVBoxLayout()
        self.editPanel() #This function create PanelDO and PanelAO
        self.layout.addLayout(self.sublayoutPanel)
      
        self.tab.setLayout(self.layout)
     
    def updateCharts(self,labelActionDOChart,labelStepDAOChart,timeInstructionDO,\
                invertDOChart,labelActionAOChart,timeInstructionAO,nbChannelsAO,\
                nbChannelsDO,nbSteps):
        '''
        Simply update the charts containing the DAO informations
        then update the panel
        '''
        self.labelActionDOChart = labelActionDOChart
        self.labelStepDAOChart = labelStepDAOChart
        self.timeInstructionDO = timeInstructionDO
        self.invertDOChart = invertDOChart
        self.nbChannelsDO = nbChannelsDO
        self.labelActionAOChart = labelActionAOChart
        self.timeInstructionAO = timeInstructionAO
        self.nbChannelsAO = nbChannelsAO
        self.nbSteps = nbSteps
        
        # print("INwupdateCharts--self.timeInstructionDO = ", self.timeInstructionDO)
        # print("INupdateCharts--self.timeInstructionAO = ", self.timeInstructionAO)
        # print("INupdateCharts--self.invertDOChart = ", self.invertDOChart)
        
        self.editPanel()

    def onChanged(self,text):
        '''
        this function allows to dynamically change the  number of steps
        '''
        
        if text:
            self.nbSteps=int(text)
            self.leStep.setText(text)
        else:
            self.leStep.setText(text)
            
        print("self.nbSteps in onChanged= ", self.nbSteps)
        print("id self.nbSteps in onChanged= ", id(self.nbSteps))

    def whichStep(self,text):
        '''
        allows to know which step will be added\removed
        '''
        
        if text:
            self.nbStepAR=int(text)
            self.leStepAR.setText(text)
        else:
            self.leStepAR.setText(text)
            
    def addStep(self):
        '''
        Allows to add a step (a column). The objects temp are temporal objects
        in which we copy the existing value of the arrays, and we add an empty
        column
        '''
        # print("self.nbSteps = ", self.nbSteps)
        self.onChanged(str(self.nbSteps+1)) #increases the value of nbSteps by one,
        #and changes the number of steps written on the GUI
        
        temptIDO = np.zeros((self.nbChannelsDO+1,self.nbSteps),dtype = int)
        templSDOC = np.asarray([["Step"]*self.nbSteps],dtype = (np.str_,25))
        temptIAO = np.zeros((self.nbChannelsAO,self.nbSteps),dtype = float)
        
        j = 0
        while j<self.nbSteps:
            if j<(self.nbStepAR-1):
                temptIDO[0][j] = self.timeInstructionDO[0][j]
                templSDOC[0][j] = self.labelStepDAOChart[0][j]
            
            #for the added step
            elif j==self.nbStepAR-1:
                temptIDO[0][j] = 0
                templSDOC[0][j] = "new"
                
            else :
                temptIDO[0][j] = self.timeInstructionDO[0][j-1]
                templSDOC[0][j] = self.labelStepDAOChart[0][j-1]
            j+=1
            
        i=0
        j=0
        while i<self.nbChannelsDO:
            while j<self.nbSteps:
                if j<(self.nbStepAR-1):
                    temptIDO[i+1][j] = self.timeInstructionDO[i+1][j]
                    
                #for the added step
                elif j==self.nbStepAR-1:
                    temptIDO[i+1][j] = 0
                    
                else :
                    temptIDO[i+1][j] = self.timeInstructionDO[i+1][j-1]
                j+=1
            j=0
            i+=1
        
        i=0
        j=0
        while i<self.nbChannelsAO:
            while j<self.nbSteps:
                if j<(self.nbStepAR-1):
                    temptIAO[i][j] = self.timeInstructionAO[i][j]
                    
                #for the added step
                elif j==self.nbStepAR-1:
                    temptIAO[i][j] = 0
                else :
                    temptIAO[i][j] = self.timeInstructionAO[i][j-1]
                j+=1
            j=0
            i+=1
            
            
        # print("ID-self.labelStepDAOChart = ", id(self.labelStepDAOChart))
        # self.labelStepDAOChart = templSDOC
        # self.timeInstructionDO = temptIDO
        # self.timeInstructionAO = temptIAO
        # print("ID-self.labelStepDAOChart = ", id(self.labelStepDAOChart))
        
        ###    Cheng !!! Importantly, it would create new variables named "self.labelStepDAOChart" with a different as the original one.
        ###     so the values will not updated to the original variables. We have to do the following ways to update the values.
        self.labelStepDAOChart.resize(templSDOC.shape, refcheck=False)
        self.labelStepDAOChart[:,:] = templSDOC
        self.timeInstructionDO.resize(temptIDO.shape, refcheck=False)
        self.timeInstructionDO[:,:] = temptIDO
        self.timeInstructionAO.resize(temptIAO.shape, refcheck=False)
        self.timeInstructionAO[:,:] = temptIAO
        
        self.editPanel() #create the panel with the new instructions   
       
    def removeStep(self):
        '''
        Allows to remove a step (a column). The objects temp are temporal objects
        in which we copy the existing value of the arrays, except one column
        '''
        
        self.onChanged(str(self.nbSteps-1)) #decreases the value of nbSteps by one,
        #and changes the number of steps written on the GUI
        
        temptIDO = np.zeros((self.nbChannelsDO+1,self.nbSteps),dtype = int)
        templSDOC = np.asarray([["Step"]*self.nbSteps],dtype = (np.str_,25))
        temptIAO = np.zeros((self.nbChannelsAO,self.nbSteps),dtype = float)
        
        j = 0
        while j<self.nbSteps:
            if j<(self.nbStepAR-1):
                temptIDO[0][j] = self.timeInstructionDO[0][j]
                templSDOC[0][j] = self.labelStepDAOChart[0][j]
            elif j>=self.nbStepAR-1:                
                temptIDO[0][j] = self.timeInstructionDO[0][j+1]
                templSDOC[0][j] = self.labelStepDAOChart[0][j+1]
            j+=1
            
        i=0
        j=0
        while i<self.nbChannelsDO:
            while j<self.nbSteps:
                if j<(self.nbStepAR-1):
                    temptIDO[i+1][j] = self.timeInstructionDO[i+1][j]
                elif j>=self.nbStepAR-1:
                    temptIDO[i+1][j] = self.timeInstructionDO[i+1][j+1]
                j+=1
            j=0
            i+=1
        
        i=0
        j=0
        while i<self.nbChannelsAO:
            while j<self.nbSteps:
                if j<(self.nbStepAR-1):
                    temptIAO[i][j] = self.timeInstructionAO[i][j]
                elif j>=self.nbStepAR-1:
                    temptIAO[i][j] = self.timeInstructionAO[i][j+1]
                j+=1
            j=0
            i+=1
            
        # print("ID-self.labelStepDAOChart = ", id(self.labelStepDAOChart))
        # self.labelStepDAOChart = templSDOC
        # self.timeInstructionDO = temptIDO
        # self.timeInstructionAO = temptIAO
        # print("ID-self.labelStepDAOChart = ", id(self.labelStepDAOChart))
        
        ###    Cheng !!! Importantly, it would create new variables named "self.labelStepDAOChart" with a different as the original one.
        ###     so the values will not updated to the original variables. We have to do the following ways to update the values.
        self.labelStepDAOChart.resize(templSDOC.shape, refcheck=False)
        self.labelStepDAOChart[:,:] = templSDOC
        self.timeInstructionDO.resize(temptIDO.shape, refcheck=False)
        self.timeInstructionDO[:,:] = temptIDO
        self.timeInstructionAO.resize(temptIAO.shape, refcheck=False)
        self.timeInstructionAO[:,:] = temptIAO
        
        self.editPanel() #create the panel with the new instructions

        
    def editPanelEmpty(self):
        '''
        Creates empty Panels
        '''
        #create the instructions            
        self.labelActionDOChart = np.asarray([["Action"]*self.nbChannelsDO],dtype = (np.str_,25))
        self.labelActionAOChart = np.asarray([["Action"]*self.nbChannelsAO],dtype = (np.str_,25))
        self.labelStepDAOChart = np.asarray([["Step"]*self.nbSteps],dtype = (np.str_,25))
        self.timeInstructionDO = np.zeros((self.nbChannelsDO+1,self.nbSteps),dtype = int)
        self.timeInstructionAO = np.zeros((self.nbChannelsAO,self.nbSteps),dtype = float)
        self.invertDOChart = np.zeros((1,self.nbChannelsDO),dtype =int)
        
        self.editPanel()
        
    def editPanel(self):
        '''
        create the panels with registered instructions
        '''
        
        if self.compteurEdition :
            #remove old panels
            self.sublayoutPanel.removeWidget(self.panelDO)
            self.panelDO.hide()
            self.sublayoutPanel.removeWidget(self.panelAO)
            self.panelAO.hide()
        else:
            self.compteurEdition=1
        # print("Before call DOPanel.PanelDO():", self.timeInstructionDO[0])
        self.panelDO = DOPanel.PanelDO(
            self,
            self.labelActionDOChart,
            self.labelStepDAOChart,
            self.timeInstructionDO,
            self.invertDOChart,
            self.nbChannelsDO,
            self.nbSteps
            )
        # print("IN editPanel, self.panelDO.timeInstructionDO[0] = ", self.panelDO.timeInstructionDO[0])
        

        self.sublayoutPanel.addWidget(self.panelDO)
        self.sublayoutPanel.addStretch()
        
        self.panelAO = AOPanel.PanelAO(
            self,
            self.labelActionAOChart,
            self.timeInstructionAO,
            self.nbChannelsAO,
            self.nbSteps
            )
        self.sublayoutPanel.addWidget(self.panelAO)

