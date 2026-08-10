# -*- coding: utf-8 -*-
"""
Created on Tue Apr 12 14:34:22 2016

@author: Sylvain

This is a program to get images from the Imaging Source self.camera

The python wrapper for the IC Imaging Control SDK from The Imaging Source (TIS)
can be found on https://github.com/morefigs/py-ic-imaging-control

WARNING : the wrapper works on Python 2. It will not work on Python 3.
Daniel upgraded the code from 2 to 3, at least the essential function that
we are using. Do not rely on the wrapper for anything else than setting and getting an
image from the self.camera.

The upgraded version can be found in the dropbox :
    Instrument Control/ImagingSourceself.camera/upgraded_version_py3
And in the same folder as this file

Version 2 :
Instead of having a linear fit to go from arduino bit to pixel
we generate an interpolating function. With the linear fit, we were not always
correctly aiming at the traps with the moving tweezer due to a few 1-2% deviations
from the fit.

NEED NOTE ON IMAGE CONVENTION PLOT
UP DOWN....

TO DO :

CRASH WHEN CAMERA WAS UNPLUGGED
"""

import sys
import time
import numpy as np

#GUI
from PyQt4.Qt import Qt
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui
import pyqtgraph.dockarea as dockarea
import matplotlib.pyplot as plt
from matplotlib.backends.backend_qt4agg import FigureCanvasQTAgg as FigureCanvas

#Camera library
from TheImagingSourceCamera.IC_ImagingControl import IC_ImagingControl

#Refiller library
from Refiller.Arduino_forRefiller_v6 import Arduino
from Refiller import orderingFunc

import generalFunc
from scipy.interpolate import interp2d

#Conversion from camera pixel to micrometer
PIXEL_TO_UM = 89.4/1000

class CameraThread(QtCore.QThread):
    def __init__(self, cam):
        QtCore.QThread.__init__(self)
        #Cam is the TrapCamera object.
        #cam.cam is the camera
        self.cam = cam.cam
        self.videoRunning = False
        self.timer = QtCore.QTimer()

    def __del__(self):
        self.wait()

    def run(self):
        self.videoRunning = True
        self.keepAcquiringImages()

    def keepAcquiringImages(self):
        if self.videoRunning:
            # needed to wait for frame ready callback
            if not self.cam.callback_registered:
                self.cam.register_frame_ready_callback()
            # reset frame ready flag
            self.cam.reset_frame_ready()
            #send hardware trigger OR call cam.send_trigger() here
            self.cam.send_trigger()
            # wait for frame ready due to trigger
            self.cam.wait_til_frame_ready(3000)
            # get the image from the camera
            dataArray = self.cam.get_image_data()
            #the return of get_image_data is strange. We only need the first number for each pixel
            dataArray = dataArray[:,:,0]
            #need to flip ud down and rotate for convention reason
            dataArray = np.flipud(dataArray)
            dataArray = np.rot90(dataArray,-1)

            ## send signal to main thread that data was acquired
            self.emit( QtCore.SIGNAL('updateFrame(PyQt_PyObject)'), dataArray)

            ## repeat the loop. Unlike a while-loop this doesnot randomly kill the video plot
            self.timer.singleShot(0, self.keepAcquiringImages)

class TrapCamera():

    def __init__(self):
        # open lib
        self.ic_ic = IC_ImagingControl()
        self.ic_ic.init_library()

        #camera
        self.cam = None
        #Minimum and maximum gain and exposure
        self.gmin = 260
        self.gmax = 1023
        self.emin = -13
        self.emax = 4

    def startLive(self):
        self.cam.start_live(show_display=True)

    def stopLive(self):
        self.cam.stop_live()

    def openCam(self):
        '''
        open first available camera device

        Copied from https://github.com/morefigs/py-ic-imaging-control
        with few modifications
        '''
        self.cam_names = self.ic_ic.get_unique_device_names()
        self.cam = self.ic_ic.get_device(self.cam_names[0])
        self.cam.open()

        # change self.camera properties to the minimum exposure and gain
        self.setExposure(exposure = -12)
        self.setGain(gain = self.gmin)

        # change self.camera settings
        formats = self.cam.list_video_formats()
        self.cam.set_video_format(formats[0])        # use first available video format
        self.cam.enable_continuous_mode(True)        # image in continuous mode
        self.cam.start_live(show_display=False)

        self.cam.enable_trigger(True)                # self.camera will wait for trigger
        if not self.cam.callback_registered:
            self.cam.register_frame_ready_callback() # needed to wait for frame ready callback

    def closeCam(self):
        if self.cam :
            self.cam.close()

    def setExposure(self, exposure=0):
        self.emin = self.cam.exposure.min
        self.emax = self.cam.exposure.max
        #Constrain the exposure to [min,max]
        exposure = max(exposure,self.emin)
        exposure = min(exposure,self.emax)
        self.cam.exposure.value = exposure

    def setGain(self, gain=0):
        self.gmin = self.cam.gain.min
        self.gmax = self.cam.gain.max
        #Constrain the gain to [min,max]
        gain = max(gain,self.gmin)
        gain = min(gain,self.gmax)
        self.cam.gain.value = gain

    def takeImage(self):
        '''
        Copied from https://github.com/morefigs/py-ic-imaging-control
        with few modifications
        '''
        if not self.cam.callback_registered:
            self.cam.register_frame_ready_callback() # needed to wait for frame ready callback

        # reset frame ready flag
        self.cam.reset_frame_ready()
        # send hardware trigger OR call self.cam.send_trigger() here
        self.cam.send_trigger()
        # wait for frame ready due to trigger
        self.cam.wait_til_frame_ready(3000)
        image = self.cam.get_image_data()

        image = np.flipud(image)
        #the return of get_image_data is strange. We only need the first number for each pixel
        image = image[:,:,0]
        image = np.rot90(image,-1)

        return image

    def __del__(self):
        self.ic_ic.close_library()
        del self

class TrapCamGUI(QtGui.QMainWindow):

    def __init__(self):
        """ In the constructor we're doing everything to get our application
            started, which is basically constructing a basic QApplication by
            its __init__ method, then adding our widgets and finally starting
            the exec_loop."""
           # Qt.QApplication.__init__(self, args)
        super(TrapCamGUI,self).__init__()
        self.initUI()

    def initUI(self):
        #Camera
        self.cam = TrapCamera()
        self.cameraThread = CameraThread(self.cam)

        #Arduinos
        self.arduino_vertical = Arduino(orientation = 'vertical')
        self.arduino_horizontal = Arduino(orientation = 'horizontal')
        self.conversion_vertical = 0.1206 #OBSOLETE
        self.conversion_horizontal = -0.1218 #OBSOLETE
        self.arduino_horiz_0 = 2650
        self.arduino_vert_0 = 2650
        self.x_0 = 0
        self.z_0 = 0
        self.ampl_horizontal = 2500
        self.ampl_vertical_high = 3100
        self.ampl_vertical_low = 4000

        #Image
        self.dataArray = np.random.normal(size=(512,512))
        self.trapImage_binary = np.random.normal(size=(512,512))
        self.mouseBlock_bool = False
        self.X_index = 0
        self.Y_index = 0

        #Traps
        self.trapsPositions = np.asarray([[10,10],[20,20]])
        self.trapsLabel = []
        self.arduino_coordinates = []
        self.n_line = 4
        self.n_column = 4
        self.N_main = 12
        self.N_reservoir = 12
        self.structure = 'triangular'

        #Moveable tweezer scan
        self.n_step = 10
        self.start_freq_vert = 500
        self.stop_freq_vert = 2000
        self.start_freq_horiz = 0
        self.stop_freq_horiz = 2100

        #Interpolating objects
        self.pixel_to_bit_horizontal = None
        self.pixel_to_bit_vertical = None

        #GUI
        self.area = dockarea.DockArea()
        self.setCentralWidget(self.area)
        self.resize(100,100)
        self.setWindowTitle('Trap Camera')
        self.createDocks()
        self.show()

    def createDocks(self):
        self.d1 = dockarea.Dock("Camera Image", size=(200, 200))  ## camera image
        self.d2 = dockarea.Dock("Camera Control", size=(200, 50))  ## camera control buttons
        self.d3 = dockarea.Dock("Finding traps", size=(200, 50))  ## finding traps buttons
        self.d4 = dockarea.Dock("Video Control", size=(200, 50))  ## video control buttons
        self.d5 = dockarea.Dock("Fitted traps", size=(200, 50))  ## fitted traps display
        self.d6 = dockarea.Dock("Moveable tweezer", size=(200, 50))  ## fitted traps display
        self.darduino_vertical = self.arduino_vertical.d1
        self.darduino_horizontal = self.arduino_horizontal.d1


        self.area.addDock(self.d1, 'left')
        self.area.addDock(self.d2, 'bottom', self.d1)
        self.area.addDock(self.d3, 'right', self.d2)
        self.area.addDock(self.d4, 'bottom', self.d2)
        self.area.addDock(self.d5, 'right', self.d1)
        self.area.addDock(self.d6, 'right', self.d3)
        self.area.addDock(self.darduino_horizontal, 'right',self.d6)
        self.area.addDock(self.darduino_vertical, 'right',self.d6)

        self.d1.hideTitleBar()
        self.d2.hideTitleBar()
        self.d3.hideTitleBar()
        self.d4.hideTitleBar()
        self.d5.hideTitleBar()
        self.d6.hideTitleBar()
        self.darduino_vertical.hideTitleBar()
        self.darduino_horizontal.hideTitleBar()

        #######################################################################
        ## dock 1:: showing the camera image
        #######################################################################
        self.w1 = pg.GraphicsLayoutWidget()

        ## add viewBoxes for camera image display
        self.vbVideoFrame = self.w1.addViewBox(lockAspect=True)

        ## Create image items
        self.imageVideoFrame = pg.ImageItem()
        self.vbVideoFrame.addItem(self.imageVideoFrame)
        self.imageVideoFrame.setImage(self.dataArray)


        #cross hair in signalgraph
        self.vLine = pg.InfiniteLine(angle=90, movable=False)
        self.hLine = pg.InfiniteLine(angle=0, movable=False)
        self.crosshair_label =  self.w1.addLabel(text='')

        self.vbVideoFrame.addItem(self.vLine, ignoreBounds=True)
        self.vbVideoFrame.addItem(self.hLine, ignoreBounds=True)
        self.vbVideoFrame.scene().sigMouseMoved.connect(self.mouseMoved)
        self.vbVideoFrame.scene().sigMouseClicked.connect(self.mouseClicked)

        #Horizontal and vertical cut plots
        self.horizPlotItem = pg.PlotItem()
        self.horizPlot = pg.PlotDataItem(self.dataArray[:,50])
        self.horizPlotItem.addItem(self.horizPlot)

        self.vertPlotItem = pg.PlotItem()
        self.vertPlot = pg.PlotDataItem(self.dataArray[50,:])
        self.vertPlotItem.addItem(self.vertPlot)

        #Fix range
        self.horizPlotItem.setYRange(0,256)
        self.vertPlotItem.setXRange(0,256)

        self.w1.addItem(self.horizPlotItem,row = 1, col= 0)
        self.w1.addItem(self.vertPlotItem,row = 0, col= 1)

        self.d1.addWidget(self.w1, row=0, col=0)

        #######################################################################
        ## dock 2: buttons to switch on/off the camera
        #######################################################################
        self.w2 = pg.LayoutWidget()

        self.label_w2 = QtGui.QLabel(""" -- Camera Control -- """)

        self.initBtn = QtGui.QPushButton('Open Camera')
        self.takeImageBtn = QtGui.QPushButton('take an Image')
        self.shutdownBtn = QtGui.QPushButton('Close Camera')

        self.takeImageBtn.setEnabled(False)

        self.w2.addWidget(self.label_w2, row=0, col=0)
        self.w2.addWidget(self.initBtn, row=1, col=0)
        self.w2.addWidget(self.takeImageBtn, row=3, col=0)
        self.w2.addWidget(self.shutdownBtn, row=6, col=0)

        self.initBtn.clicked.connect(self.openCam)
        self.takeImageBtn.clicked.connect(self.takeImage)
        self.shutdownBtn.clicked.connect(self.closeCam)

        self.d2.addWidget(self.w2, row=0, col=0)

        #######################################################################
        ## dock 3: Finding traps
        #######################################################################

        self.w3 = pg.LayoutWidget()

        # add buttons for ROI and background
        self.label_w3 = QtGui.QLabel(""" -- Finding traps -- """)

        self.findSpotCoordinates_btn = QtGui.QPushButton('Find single spot coordinates')

        self.binaryLabel = QtGui.QLabel('Threshold')
        self.sldbinary = QtGui.QSlider(QtCore.Qt.Horizontal, self)
        self.sldbinary.setGeometry(QtCore.QRect(120, 380, 321, 31))
        self.sldbinary.setOrientation(QtCore.Qt.Horizontal)
        self.sldbinary.setRange(0,255)
        self.sldbinary.setValue(100)
        self.sldbinary.setSingleStep(1)

        self.findTraps_btn = QtGui.QPushButton('Find Traps')
        self.saveTraps_btn = QtGui.QPushButton('Save Traps')

        self.array_type_group = QtGui.QButtonGroup()
        self.bravais_lattice_radio = QtGui.QRadioButton('Bravais Lattice')
        self.circle_radio = QtGui.QRadioButton('Circles')
        self.array_type_group.addButton(self.bravais_lattice_radio, 1)
        self.array_type_group.addButton(self.circle_radio, 2)
        self.array_type_group.setExclusive(True)
        self.circle_radio.setChecked(True)

        self.n_line_label = QtGui.QLabel('n_line : ')
        self.n_line_edit = QtGui.QLineEdit(str(self.n_line))
        self.n_column_label = QtGui.QLabel('n_column : ')
        self.n_column_edit = QtGui.QLineEdit(str(self.n_column))
        self.N_main_label = QtGui.QLabel('N_main : ')
        self.N_main_edit = QtGui.QLineEdit(str(self.N_main))
        self.N_reservoir_label = QtGui.QLabel('N_reservoir : ')
        self.N_reservoir_edit = QtGui.QLineEdit(str(self.N_reservoir))

        self.n_line_edit.setEnabled(False)
        self.n_column_edit.setEnabled(False)
        
        self.distance_label = QtGui.QLabel('distance AB: ')
        self.distance_label_um = QtGui.QLabel('-- um')
        self.A_label = QtGui.QLabel('A : ')
        self.A_edit = QtGui.QLineEdit('1')
        self.B_label = QtGui.QLabel('B : ')
        self.B_edit = QtGui.QLineEdit('2')
        
        
        self.array_type_group.buttonClicked.connect(self.arrayTypeChanged)
        self.sldbinary.valueChanged.connect(self.binarySliderMoved)
        self.findTraps_btn.pressed.connect(self.autosetTrapsClicked)
        self.saveTraps_btn.pressed.connect(self.saveTrapsPositions)
        self.findSpotCoordinates_btn.pressed.connect(self.findSpotCoordinates)
        self.A_edit.editingFinished.connect(self.trapDistance)
        self.B_edit.editingFinished.connect(self.trapDistance)

        self.w3.addWidget(self.label_w3, row=0, col=0)
        self.w3.addWidget(self.findSpotCoordinates_btn, row = 1, col= 0)
        self.w3.addWidget(self.findTraps_btn, row=2, col=0)
        self.w3.addWidget(self.binaryLabel, row=2, col=1)
        self.w3.addWidget(self.sldbinary, row=2, col=2)
        self.w3.addWidget(self.bravais_lattice_radio, row = 3, col = 0)
        self.w3.addWidget(self.circle_radio, row = 3, col = 1)
        self.w3.addWidget(self.saveTraps_btn, row=4, col=0)
        self.w3.addWidget(self.n_line_label, row=5, col=0)
        self.w3.addWidget(self.n_line_edit, row=5, col=1)
        self.w3.addWidget(self.n_column_label, row=5, col=2)
        self.w3.addWidget(self.n_column_edit, row=5, col=3)
        self.w3.addWidget(self.N_main_label, row=6, col=0)
        self.w3.addWidget(self.N_main_edit, row=6, col=1)
        self.w3.addWidget(self.N_reservoir_label, row=6, col=2)
        self.w3.addWidget(self.N_reservoir_edit, row=6, col=3)
        self.w3.addWidget(self.distance_label, row=7, col=0)
        self.w3.addWidget(self.distance_label_um, row=7, col=1)
        self.w3.addWidget(self.A_label, row=8, col=0)
        self.w3.addWidget(self.A_edit, row=8, col=1)
        self.w3.addWidget(self.B_label, row=8, col=2)
        self.w3.addWidget(self.B_edit, row=8, col=3)
        self.d3.addWidget(self.w3, row=0, col=0)

        #######################################################################
        ## dock 4: Video Control (start/stop)
        #######################################################################

        self.w4 = pg.LayoutWidget()

        # add buttons for ROI and background
        self.label_w4 = QtGui.QLabel(""" -- Video Control -- """)
        self.startVidBtn = QtGui.QPushButton('start Video')
        self.stopVidBtn = QtGui.QPushButton('stop Video')
        self.fixRangeBtn = QtGui.QPushButton('Fix axis range')
        self.exposureLabel = QtGui.QLabel('Exposure')
        self.exposureEdit = QtGui.QLineEdit(str(-12))
        self.sldExposure = QtGui.QSlider(QtCore.Qt.Horizontal, self)
        self.sldExposure.setGeometry(QtCore.QRect(120, 380, 321, 31))
        self.sldExposure.setOrientation(QtCore.Qt.Horizontal)
        self.sldExposure.setMinimum(self.cam.emin)
        self.sldExposure.setMaximum(self.cam.emax)
        self.sldExposure.setValue(-12)

        self.gainLabel = QtGui.QLabel('gain')
        self.gainEdit = QtGui.QLineEdit(str(self.cam.gmin))
        self.sldGain = QtGui.QSlider(QtCore.Qt.Horizontal, self)
        self.sldGain.setGeometry(QtCore.QRect(120, 380, 321, 31))
        self.sldGain.setOrientation(QtCore.Qt.Horizontal)
        self.sldGain.setMinimum(self.cam.gmin)
        self.sldGain.setMaximum(self.cam.gmax)
        self.sldGain.setValue(self.cam.gmin)

        self.stopVidBtn.setEnabled(False)
        self.startVidBtn.clicked.connect(self.startVideo)
        self.stopVidBtn.clicked.connect(self.stopVideo)
        self.fixRangeBtn.clicked.connect(self.fixRange)
        self.exposureEdit.returnPressed.connect(self.updateExposure)
        self.gainEdit.returnPressed.connect(self.updateGain)
        self.sldExposure.valueChanged.connect(self.updateExposureSlider)
        self.sldGain.valueChanged.connect(self.updateGainSlider)

        self.w4.addWidget(self.label_w4, row=0, col=0)
        self.w4.addWidget(self.startVidBtn, row=1, col=0)
        self.w4.addWidget(self.stopVidBtn, row=1, col=1)
        self.w4.addWidget(self.exposureLabel, row=3, col=0)
        self.w4.addWidget(self.sldExposure, row=3, col=1)
        self.w4.addWidget(self.exposureEdit, row=3, col=2)
         #DOES NOT WORK... DONT KNOW WHY
        self.w4.addWidget(self.gainLabel, row=4, col=0)
        self.w4.addWidget(self.sldGain, row=4, col=1)
        self.w4.addWidget(self.gainEdit, row=4, col=2)

        self.d4.addWidget(self.w4, row=0, col=0)

        #######################################################################
        ## dock 5: Showing the fitted traps
        #######################################################################

        self.w5 = pg.LayoutWidget()

        self.fig_scatter = plt.figure()
        self.canvas_scatter = FigureCanvas(self.fig_scatter)
        self.ax_scatter = self.fig_scatter.add_subplot(1,1,1)
        self.ax_scatter.set_aspect(1)

        self.plot_scatter = self.ax_scatter.scatter(10,10,s=200,c='g',alpha=.8)

        self.w5.addWidget(self.canvas_scatter, row=0, col=0)

        self.d5.addWidget(self.w5, row=0, col=0)

        #######################################################################
        ## dock 6: Moveable tweezer
        #######################################################################

        self.w6 = pg.LayoutWidget()

        # add buttons for ROI and background
        self.label_w6 = QtGui.QLabel(""" -- Moveable tweezer -- """)
        self.scanMoveTweezer_btn = QtGui.QPushButton('Scan Tweezer (n step :)')
        self.scanMoveTweezer_step_edit = QtGui.QLineEdit(str(self.n_step))
        self.scan_freq_vert_label = QtGui.QLabel('Vert :')
        self.start_freq_vert_edit = QtGui.QLineEdit(str(self.start_freq_vert))
        self.stop_freq_vert_edit = QtGui.QLineEdit(str(self.stop_freq_vert))
        self.scan_freq_horiz_label = QtGui.QLabel('Horiz :')
        self.start_freq_horiz_edit = QtGui.QLineEdit(str(self.start_freq_horiz))
        self.stop_freq_horiz_edit = QtGui.QLineEdit(str(self.stop_freq_horiz))
        self.goToTrap_btn = QtGui.QPushButton('Go to trap : ')
        self.goToTrap_edit = QtGui.QLineEdit('0')
        self.goToPixel_btn = QtGui.QPushButton('Go to pixel : ')
        self.goToPixel_x_edit = QtGui.QLineEdit('400')
        self.goToPixel_z_edit = QtGui.QLineEdit('400')
        self.createInterpolatingFunction_btn = QtGui.QPushButton('Create interpolating functions')
        self.loadInterpolatingFunction_btn = QtGui.QPushButton('Load')

        self.createInterpolatingFunction_btn.pressed.connect(self.createInterpolatingFunction_clicked)
        self.loadInterpolatingFunction_btn.pressed.connect(self.loadInterpolatingFunction)
        self.goToTrap_btn.pressed.connect(self.goToTrap)
        self.goToTrap_edit.returnPressed.connect(self.goToTrap)
        self.goToPixel_btn.pressed.connect(self.goToPixel_clicked)
        self.goToPixel_x_edit.returnPressed.connect(self.goToPixel_clicked)
        self.goToPixel_z_edit.returnPressed.connect(self.goToPixel_clicked)
        self.scanMoveTweezer_btn.pressed.connect(self.scanMoveTweezer)

        self.w6.addWidget(self.label_w6, row=0, col=0)
        self.w6.addWidget(self.scanMoveTweezer_btn, row=1, col=0)
        self.w6.addWidget(self.scanMoveTweezer_step_edit, row=1, col=1)
        self.w6.addWidget(self.scan_freq_vert_label, row=2, col=0)
        self.w6.addWidget(self.start_freq_vert_edit, row=2, col=1)
        self.w6.addWidget(self.stop_freq_vert_edit, row=2, col=2)
        self.w6.addWidget(self.scan_freq_horiz_label, row=3, col=0)
        self.w6.addWidget(self.start_freq_horiz_edit, row=3, col=1)
        self.w6.addWidget(self.stop_freq_horiz_edit, row=3, col=2)
        self.w6.addWidget(self.goToTrap_btn, row=5, col=0)
        self.w6.addWidget(self.goToTrap_edit, row=5, col=1)
        self.w6.addWidget(self.goToPixel_btn, row=6, col=0)
        self.w6.addWidget(self.goToPixel_x_edit, row=6, col=1)
        self.w6.addWidget(self.goToPixel_z_edit, row=6, col=2)
        self.w6.addWidget(self.createInterpolatingFunction_btn, row=8, col=0)
        self.w6.addWidget(self.loadInterpolatingFunction_btn, row=8, col=1)

        self.d6.addWidget(self.w6, row=0, col=0)

    def openCam(self):
        self.cam.openCam()
        self.initBtn.setEnabled(False)
        self.takeImageBtn.setEnabled(True)
        self.arduino_horizontal.openSerialConnection()
        self.arduino_vertical.openSerialConnection()
        self.startVideo()

    def closeCam(self):
        self.stopVideo()
        self.cam.closeCam()
        self.initBtn.setEnabled(True)
        self.takeImageBtn.setEnabled(False)
        self.arduino_horizontal.closeSerialConnection()
        self.arduino_vertical.closeSerialConnection()

    def takeImage(self):
        self.dataArray = self.cam.takeImage()
        self.showImage(self.dataArray)

        return self.dataArray

    def showImage(self,image):
        self.imageVideoFrame.setImage(image)

    def startVideo(self):
        self.stopVidBtn.setEnabled(True)
        self.startVidBtn.setEnabled(False)
        self.takeImageBtn.setEnabled(False)

        #Create the camera thread
        self.cameraThread = CameraThread(self.cam)
        self.connect(
            self.cameraThread,
            QtCore.SIGNAL("updateFrame(PyQt_PyObject)"),
            self.frameAcquired,Qt.DirectConnection
            )

        #Launch the thread
        self.cameraThread.videoRunning = True
        self.cameraThread.start()

    def stopVideo(self):
        self.stopVidBtn.setEnabled(False)
        self.startVidBtn.setEnabled(True)
        self.takeImageBtn.setEnabled(True)

        #Stop the camera thread
        if self.cameraThread :
            self.cameraThread.videoRunning = False
            self.cameraThread.wait()
            #Delete it
            del self.cameraThread
            self.cameraThread = []

    def fixRange(self):
        #Fix range
        self.horizPlotItem.setYRange(0,256)
        self.vertPlotItem.setXRange(0,256)


    def updateExposure(self):
        exposure = int(float(self.exposureEdit.text()))
        self.sldExposure.setValue(exposure)
        self.cam.setExposure(exposure)

    def updateExposureSlider(self):
        exposure = self.sldExposure.value()
        self.exposureEdit.setText(str(exposure))
        self.cam.setExposure(exposure)

    def updateGain(self):
        gain = int(float(self.gainEdit.text()))
        self.sldGain.setValue(gain)
        self.cam.setGain(gain)

    def updateGainSlider(self):
        gain = int(self.sldGain.value())
        self.gainEdit.setText(str(gain))
        self.cam.setExposure(gain)

    def arrayTypeChanged(self):
        if self.array_type_group.checkedId() == 1:
            self.N_main_edit.setEnabled(False)
            self.N_reservoir_edit.setEnabled(False)
            self.n_line_edit.setEnabled(True)
            self.n_column_edit.setEnabled(True)

        elif self.array_type_group.checkedId() == 2:
            self.N_main_edit.setEnabled(True)
            self.N_reservoir_edit.setEnabled(True)
            self.n_line_edit.setEnabled(False)
            self.n_column_edit.setEnabled(False)

    def mouseClicked(self):
        '''
        switch the mouse block when you click
        '''
        self.mouseBlock_bool = not(self.mouseBlock_bool)

    def mouseMoved(self,evt):
        '''
        See http://stackoverflow.com/questions/17783428/how-to-draw-crosshair-and-plot-mouse-position-in-pyqtgraph
        and http://stackoverflow.com/questions/22844768/crosshair-class-in-pyqtgraph
        '''
        #If the mouse is not blocked, move the crosshair
        if not(self.mouseBlock_bool):
            #Move the crosshair and update the label
            pos = evt

            mousePoint = self.vbVideoFrame.mapSceneToView(pos)
            X = mousePoint.x()
            Y = mousePoint.y()

            self.crosshair_label.setText('%d, %d'%(X,Y), color=(250, 0, 0))
            self.vLine.setPos(X)
            self.hLine.setPos(Y)

            #Plot data along the horizontal / vertical line

            if Y >= 0 and Y < len(self.dataArray[0]):
                self.Y_index = int(Y)
                horiz_cut =  self.dataArray[:,self.Y_index]
                self.horizPlot.setData(horiz_cut)
            if X >= 0 and X < len(self.dataArray):
                self.X_index = int(X)
                vert_cut =  self.dataArray[self.X_index,:]
                self.vertPlot.setData(vert_cut,np.arange(len(vert_cut)))

    def frameAcquired(self,image):
        #Update the video frame
        self.dataArray = image
        self.showImage(self.dataArray)
        #Update the cut
        horiz_cut =  self.dataArray[:,self.Y_index]
        self.horizPlot.setData(horiz_cut)
        vert_cut =  self.dataArray[self.X_index,:]
        self.vertPlot.setData(vert_cut,np.arange(len(vert_cut)))

    def binarySliderMoved(self):
        self.trapImage_binary = self.getBinaryImage(self.dataArray,self.sldbinary.value())
        self.showImage(self.trapImage_binary)

    def getBinaryImage(self,dataArray, threshold):
        trapImage_binary = (dataArray > threshold).astype(int)
        return trapImage_binary

    def findSpotCoordinates(self):
        x, z, I = orderingFunc.getMaximumPosition(self.dataArray)
        print('Maximum at :', time.strftime('%M:%S'))
        print('x : ',x)
        print('z : ',z)
   
    def trapDistance(self):
        A_index = int(float(self.A_edit.text()))
        B_index = int(float(self.B_edit.text()))
    
        A = self.trapsPositions[A_index-1]
        B = self.trapsPositions[B_index-1]
        
        d = np.sqrt( (A[0]-B[0])**2 + (A[1]-B[1])**2) * PIXEL_TO_UM        
        
        self.distance_label_um.setText('%.2f um'%d)
        
    def autosetTrapsClicked(self):
        '''
        Get the binary image
        Get the traps Positions for autosetTraps function
        Then update the scatter plot
        '''
        self.trapImage_binary = self.getBinaryImage(self.dataArray,self.sldbinary.value())

        #Find the traps
        self.trapsPositions = orderingFunc.autosetTraps(
            image = self.dataArray,
            image_binary = self.trapImage_binary,
            )

        #Order the traps
        if self.array_type_group.checkedId() == 1 :
            self.trapsPositions = orderingFunc.orderTraps(
                 array = self.trapsPositions,
                 n_line = int(float(self.n_line_edit.text())),
                 n_column = int(float(self.n_column_edit.text()))
                 )

        elif self.array_type_group.checkedId() == 2 :
             self.trapsPositions = orderingFunc.orderTrapsCircles(
                 array = self.trapsPositions,
                 N_main = int(float(self.N_main_edit.text())),
                 N_reservoir = int(float(self.N_reservoir_edit.text()))
                 )

        #Update the scatter plot
        self.scatterPlotTraps()

    def saveTrapsPositions(self):
        '''
        Save the trap position as :
            (index)    (x-pos)   (z-pos)
         all tab-separated
        '''
        filename = 'traps.dat'

        if self.array_type_group.checkedId() == 1 :
            header = 'n_column'+'\t'+str(int(float(self.n_column_edit.text())))+'\t'
            header += 'n_line '+'\t'+str(int(float(self.n_line_edit.text())))+'\n'
        elif self.array_type_group.checkedId() == 2 :
            header = 'N_main'+'\t'+str(int(float(self.N_main_edit.text())))+'\t'
            header += 'N_reservoir '+'\t'+str(int(float(self.N_reservoir_edit.text())))+'\n'

        data = [[index+1,trapsPos[0],trapsPos[1]] for index, trapsPos in enumerate(self.trapsPositions)]
        generalFunc.save(filename,data,header)

    def loadTrapsPositions(self):
        '''
        Load the trap position as :
            (index)    (x-pos)   (z-pos)
         all tab-separated
        '''
        filename = 'traps.dat'
        data = generalFunc.load(filename)
        data = np.asarray(data).astype(np.float).astype(np.int)
        self.trapsPositions = data[:,1:]#remove the index
        return data

    def scatterPlotTraps(self):
        '''
        Plot the traps using trapsPositions
        Convention :

        trasPositions[:,0] -> x-coordinates
        trasPositions[:,1] -> z-coordinates
        '''
        #Remove the old traps and labels
        self.ax_scatter.clear()
        #Create the new traps
        self.plot_scatter = self.ax_scatter.scatter(
            x = self.trapsPositions[:,0],
            y = self.trapsPositions[:,1],
            s=200,
            c='g',
            alpha=.8
            )
        #Create the new label
        for i, trapPos in enumerate(self.trapsPositions):
            traplabel = self.ax_scatter.annotate(
                s = str(i+1),
                xy= (trapPos[0], trapPos[1]),
                ha='center',
                va='center',
                color='black'
                )
            self.trapsLabel.append(traplabel)

        xm = np.amin(self.trapsPositions[:,0])
        xM = np.amax(self.trapsPositions[:,0])
        xc = (xm+xM)/2
        ym = np.amin(self.trapsPositions[:,1])
        yM = np.amax(self.trapsPositions[:,1])
        yc = (ym+yM)/2
        span = np.amax([xM-xm, yM-ym])/2+10

        self.ax_scatter.set_xlim(xc-span,xc+span)
        self.ax_scatter.set_ylim(yc-span,yc+span)
        #Draw the result
        self.canvas_scatter.draw()

    def scanMoveTweezer(self):
        '''
        2D Scan the moveable tweezer from start_freq to stop_freq
        by doing n_step

        Save the tweezer position as :
            (freq_horiz)    (freq_vert)   (x-pos)   (z-pos)    (intensity)
         all tab-separated
        '''
        self.n_step = int(float(self.scanMoveTweezer_step_edit.text()))
        self.start_freq_vert = int(float(self.start_freq_vert_edit.text()))
        self.stop_freq_vert = int(float(self.stop_freq_vert_edit.text()))
        self.start_freq_horiz = int(float(self.start_freq_horiz_edit.text()))
        self.stop_freq_horiz = int(float(self.stop_freq_horiz_edit.text()))

        scanFreq_vert = np.linspace(self.start_freq_vert, self.stop_freq_vert, self.n_step).astype(int)
        scanFreq_horiz = np.linspace(self.start_freq_horiz, self.stop_freq_horiz, self.n_step).astype(int)
        result_list = []

        for freq_vert in scanFreq_vert :
            for freq_horiz in scanFreq_horiz :
                #Update the arduino output
                self.arduino_vertical.DAC0_edit.setText(str(freq_vert))
                self.arduino_vertical.lineEditValueChanged()
                self.arduino_horizontal.DAC0_edit.setText(str(freq_horiz))
                self.arduino_horizontal.lineEditValueChanged()
                time.sleep(0.01)
                #Take an image
                self.dataArray = self.takeImage()
                #Find the trap center
                x, z, maximum = orderingFunc.getMaximumPosition(
                    image = self.dataArray,
                    )
                #Add the result
                result = [freq_horiz, freq_vert, x, z, maximum]
                result_list.append(result)

        #Save the scanned positions
        filename = 'scan.dat'
        header = '#Freq_H \t Freq_V \t X \t Z \t Intensity \n'
        generalFunc.save(filename,result_list,header)

    def goToTrap(self):
        '''
        Move the moveable tweezer to a given trap
        '''
        trapIndex = int(float(self.goToTrap_edit.text()))-1
        if trapIndex <= len(self.trapsPositions) :
            pix_x, pix_z = self.trapsPositions[trapIndex]
            #Find the good value to send to the arduino using the interpolation functions
            self.goToPixel(pix_x,pix_z)

    def goToPixel_clicked(self):
        pix_x = int(float(self.goToPixel_x_edit.text()))
        pix_z = int(float(self.goToPixel_z_edit.text()))
        self.goToPixel(pix_x,pix_z)

    def goToPixel(self,pix_x,pix_z):
        '''
        Move the moeable tweezer to a given pixel using the interpolating function
        '''
        #Find the good value to send to the arduino using the interpolation functions
        horiz_bit = self.pixel_to_bit_horizontal(pix_x,pix_z)
        vert_bit = self.pixel_to_bit_vertical(pix_x,pix_z)
        #Update the value on the arduino
        self.arduino_horizontal.sld0.setValue(horiz_bit)
        self.arduino_vertical.sld0.setValue(vert_bit)

    def createInterpolatingFunction_clicked(self):
        self.createInterpolatingFunction(n_step = self.n_step)

    def createInterpolatingFunction(self, n_step = 10):
        '''
        Create two interpolating function from the moveable tweezer scan

            pixel_to_bit_horizontal (x,z) -> horizontal arduino bit [0,4095]
            pixel_to_bit_vertical (x,z) -> vertical arduino bit [0,4950]

            where (x,z) are the coordinates of a trap camera pixel that we want to aim at

        For the interpolation method interp2d see :
            http://docs.scipy.org/doc/scipy-0.14.0/reference/generated/scipy.interpolate.interp2d.html

            f = interp2d(x,y,z) returns an object.
            In our case :
                x and y are the pixel coordinates pix_x, pix_z
                z is the horizontal or vertical bit
            Note : x and y does not lie on a regular grid

            the object f can be latter call as :
                f(x,y) where x and y can be scalars or arrays
                and will return the interpolated value at the position (x,y)


        Sharing the interpolation with other programs (like the refiller program)
            we can :
                1) save the object (requires json or pickle)
                2) or save the interpolating coefficients f.tck

            f.tck is an array with can be saved easily with np.save() and
            loaded with np.load()

        The scan results is saved in the scan.dat file as :
            [horiz bit, vert bit, pix_x, pix_z, intensity]
        The ordering is :
            horiz_bit 0, vert_bit 0
            horiz_bit 0, vert_bit 1
            ...
            horiz_bit 0, vert_bit n_step
            horiz_bit 1, vert_bit 0
            ...
            horiz_bit 1, vert_bit n_step
            ...
            ...
        '''
        filename = 'scan.dat'
        data = generalFunc.load(filename)
        data = np.asarray(data).astype(np.float)

        data = data.reshape((n_step,n_step,5))

        #The data format is [horiz bit, vert bit, pix_x, pix_z, intensity]
        horiz_bit = data[:,:,0]
        vert_bit = data[:,:,1]
        pix_x = data[:,:,2]
        pix_z = data[:,:,3]
        #For future use
        #intensity = data[:,4]

        #create the interpolating objects
        self.pixel_to_bit_horizontal = interp2d(
            x = pix_x,
            y = pix_z,
            z = horiz_bit,
            kind = 'linear'
        )

        self.pixel_to_bit_vertical = interp2d(
            x = pix_x,
            y = pix_z,
            z = vert_bit,
            kind = 'linear'
        )

        pix_x_min = np.amin(pix_x)
        pix_x_max = np.amax(pix_x)
        pix_z_min = np.amin(pix_z)
        pix_z_max = np.amax(pix_z)

        xnew = np.linspace(pix_x_min,pix_x_max,20)
        ynew = np.linspace(pix_z_min,pix_z_max,20)

        horiz_bit_interpolated = self.pixel_to_bit_horizontal(xnew, ynew)
        vert_bit_interpolated = self.pixel_to_bit_vertical(xnew, ynew)

        #Plot the scan and the interpolating function
        fig = plt.figure()

        plt.subplot(2, 2, 1)
        plt.pcolor(pix_x,pix_z,horiz_bit)
        plt.title('Horizontal scanned')
        plt.colorbar()

        plt.subplot(2, 2, 2)
        plt.pcolor(xnew,ynew,horiz_bit_interpolated)
        plt.title('Horizontal interpolated')
        plt.colorbar()

        plt.subplot(2, 2, 3)
        plt.pcolor(pix_x,pix_z,vert_bit)
        plt.title('Vertical scanned')
        plt.colorbar()

        plt.subplot(2, 2, 4)
        plt.pcolor(xnew,ynew,vert_bit_interpolated)
        plt.title('Vertical interpolated')
        plt.colorbar()

        fig.subplots_adjust(hspace=0.4, wspace = 0.4)

        #We save the interpolating coefficient
        np.save('interpolating_coeff_HORIZ.npy',self.pixel_to_bit_horizontal.tck)
        np.save('interpolating_coeff_VERT.npy',self.pixel_to_bit_vertical.tck)
        plt.show()

    def loadInterpolatingFunction(self):
        self.pixel_to_bit_horizontal, self.pixel_to_bit_vertical = generalFunc.loadInterpolatingFunctions()

    def __del__(self):
        plt.close('all')
        del self.cam
        del self.cameraThread
        del self.arduino_horizontal
        del self.arduino_vertical
        del self

def trapCamera_main():
    app = QtGui.QApplication([])
    ## if running on windows, set taskbar icon
    if sys.platform=='win32':
        if sys.getwindowsversion()[0]==6:
            import ctypes
            myappid = 'trapCamera_main' # arbitrary string
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)

    trapCamGUI = TrapCamGUI()
    try :
        ret = app.exec_()
    except Exception as err:
        print('Close event has been raised ',type(err))
    finally :
        del trapCamGUI
    return ret

## Start Qt event loop unless running in interactive mode or using pyside.
if __name__ == '__main__':
#  print('Wrong file dude')
    trapCamera_main()