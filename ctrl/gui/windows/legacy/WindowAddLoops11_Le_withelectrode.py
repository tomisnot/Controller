# -*- coding: utf-8 -*-
"""
Created on Mon Nov 21 14:34:54 2016

@author: CHADOQ
"""
import os
from PyQt5 import QtWidgets, QtCore, QtGui
import numpy as np
import matplotlib
#matplotlib.use('Qt5Agg')  # 使用Qt5作为后端
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
import matplotlib.pyplot as plt
import traceback

# R31 G2: 继承 BaseWindow 统一约定
from ctrl.gui.base import BaseWindow


class AddLoopsWindow (BaseWindow):

    setSLParamSignal = QtCore.pyqtSignal()
    eraseSLSignal = QtCore.pyqtSignal()

    def __init__(self,parent,tab):
        QtWidgets.QWidget.__init__(self)
        super().__init__(parent=parent, tab=tab)  # R31 G2: BaseWindow 初始化

        self.parent = parent

        #Tab where to put the loop windows
        self.tab = tab

        self.dummy_container = None
        self.dummy_lock_list = []
        self.dummy_display_checkbox = None
        self.dummy_list_widget = None
        self.paramSL = []
        self.despacito_list = []
        self.list_widgets_per_SL = []
        self.nbLoops = 0
                
        self.creationInterface()
        self.initDummyInfoPanel()
        
        
    def creationInterface (self):
        self.setWindowTitle("Add Loops")
        
        # 1. 创建主布局（水平布局：SL滚动区域 + Dummy信息栏）
        self.main_h_layout = QtWidgets.QHBoxLayout(self)
        self.main_h_layout.setContentsMargins(10, 10, 10, 10)
        self.main_h_layout.setSpacing(10)
        
        # 2. 创建SL区域的滚动容器
        self.sl_scroll_area = QtWidgets.QScrollArea()
        self.sl_scroll_area.setWidgetResizable(True)  # 滚动区域自适应内容大小
        self.sl_scroll_area.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.sl_scroll_area.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        
        # 3. SL区域的核心Widget和布局
        self.sl_widget = QtWidgets.QWidget()
        self.layout = QtWidgets.QGridLayout(self.sl_widget)
        self.layout.setContentsMargins(5, 5, 5, 5)
        self.layout.setSpacing(5)
        
        # 完全恢复参考代码的列拉伸因子设置
        for col in range(15):
            self.layout.setColumnStretch(col, 1)
        self.layout.setColumnStretch(11, 3)
        self.layout.setColumnStretch(12, 3)
        
        # 顶部按钮区域
        self.addOneLoopButton = QtWidgets.QPushButton("Add one loop",self)
        self.addOneLoopButton.clicked.connect(self.addOneLoop)
        self.layout.addWidget(self.addOneLoopButton,0,0)
        
        self.switchLoopLabel1 = QtWidgets.QLabel(self)
        self.switchLoopLabel1.setText("Swich loop n°")
        self.layout.addWidget(self.switchLoopLabel1,0,2)
        self.switchLoopLabel2 = QtWidgets.QLabel(self)
        self.switchLoopLabel2.setText("and")
        self.layout.addWidget(self.switchLoopLabel2,0,4)
        self.switchLoopLE1 = QtWidgets.QLineEdit(self)
        self.switchLoopLE1.textChanged[str].connect(self.whichSwitchLoop1)
        self.layout.addWidget(self.switchLoopLE1,0,3)
        self.switchLoopLE2 = QtWidgets.QLineEdit(self)
        self.switchLoopLE2.textChanged[str].connect(self.whichSwitchLoop2)
        self.layout.addWidget(self.switchLoopLE2,0,5)
        self.switchLoopButton = QtWidgets.QPushButton("Switch",self)
        self.switchLoopButton.clicked.connect(self.switchLoops)
        self.layout.addWidget(self.switchLoopButton,0,6)
        
        self.removeLoopLabel = QtWidgets.QLabel(self)
        self.removeLoopLabel.setText("Remove Loop n°")
        self.layout.addWidget(self.removeLoopLabel,0,9)
        self.removeLoopLE = QtWidgets.QLineEdit(self)
        self.removeLoopLE.textChanged[str].connect(self.whichRemoveLoop)
        self.layout.addWidget(self.removeLoopLE,0,10)
        self.removeLoopButton = QtWidgets.QPushButton("Remove",self)
        self.removeLoopButton.clicked.connect(self.removeLoop)
        self.layout.addWidget(self.removeLoopButton,0,11)
        
        self.eraseSLButton = QtWidgets.QPushButton("No Loop",self)
        self.eraseSLButton.clicked.connect(self.eraseSL)
        self.layout.addWidget(self.eraseSLButton,0,13)
        
        self.setSLParametersButton = QtWidgets.QPushButton("OK",self)
        self.setSLParametersButton.clicked.connect(self.setSLParameters)
        self.layout.addWidget(self.setSLParametersButton,0,14)
        
        # 显示Dummy的勾选框（放在顶部按钮行）
        self.dummy_display_checkbox = QtWidgets.QCheckBox("显示Dummy Lock信息栏", self)
        self.dummy_display_checkbox.setChecked(True)
        self.dummy_display_checkbox.stateChanged.connect(self.toggle_dummy_display)
        self.layout.addWidget(self.dummy_display_checkbox, 0, 16)
        
        # 恢复原始的变量初始化位置
        self.paramSL = []
        self.despacito_list = []
        self.list_widgets_per_SL = []
        self.nbLoops = 0
        
        # 设置行拉伸，让SL区域自适应垂直空间（关键：去掉AlignCenter）
        for row in range(1, 100):  # 扩大行范围
            self.layout.setRowStretch(row, 1)
        
        # 将SL widget放入滚动区域
        self.sl_scroll_area.setWidget(self.sl_widget)
        
        # 4. 将滚动区域添加到主水平布局
        self.main_h_layout.addWidget(self.sl_scroll_area, stretch=8)  # 占80%宽度
        
        # 5. 设置tab的布局
        self.tab.setLayout(self.main_h_layout)
        
    # ---------------------- 优化：Dummy信息栏相关方法 ----------------------
    def initDummyInfoPanel(self):
        """创建右侧Dummy信息栏，固定宽度，不挤压原有Loop区域"""
        # 初始化dummy_list_widget为None（防止重复创建）
        self.dummy_list_widget = None
        
        # 1. Dummy容器（垂直布局）
        self.dummy_container = QtWidgets.QWidget()
        self.dummy_container.setFixedWidth(280)  # 固定宽度
        dummy_layout = QtWidgets.QVBoxLayout(self.dummy_container)
        dummy_layout.setContentsMargins(10, 10, 10, 10)
        dummy_layout.setSpacing(8)
        
        # 2. 标题（与原有风格一致）
        dummy_title = QtWidgets.QLabel("Dummy Lock List")
        dummy_title.setStyleSheet("font-weight: bold; font-size: 12px; text-align: center;")
        dummy_layout.addWidget(dummy_title)
        
        # 3. 列表展示区（使用最小高度而非固定高度）
        self.dummy_list_widget = QtWidgets.QListWidget()
        self.dummy_list_widget.setMinimumHeight(200)  # 最小高度，允许收缩
        self.dummy_list_widget.setMaximumHeight(600)  # 最大高度，避免过高
        self.dummy_list_widget.setStyleSheet("border: 1px solid #ccc;")
        dummy_layout.addWidget(self.dummy_list_widget)
        
        # 4. 刷新按钮
        refresh_btn = QtWidgets.QPushButton("刷新Dummy列表")
        refresh_btn.setStyleSheet("padding: 5px;")
        refresh_btn.clicked.connect(self.refresh_dummy_list)
        dummy_layout.addWidget(refresh_btn)
        
        # 5. 填充空白（让按钮贴底）
        dummy_layout.addStretch(1)
        
        # 6. 添加到主水平布局最右侧（占20%宽度）
        self.main_h_layout.addWidget(self.dummy_container, stretch=2)
        
        # 初始刷新一次列表
        self.refresh_dummy_list()
        
    def toggle_dummy_display(self, state):
        """切换是否显示Dummy Lock列表"""
        if self.dummy_container is not None:
            self.dummy_container.setVisible(state == QtCore.Qt.Checked)
            self.main_h_layout.invalidate()

    def refresh_dummy_list(self):
        try:
            if self.dummy_list_widget is None:
                return
                
            self.dummy_list_widget.clear()
            dummy_lock_path = getattr(self.parent, 'dirnameforDummyLock', '')
            dummy_lock_path = dummy_lock_path.replace("\\", "/")
            print(dummy_lock_path)

            # 检查文件是否存在
            if not os.path.exists(dummy_lock_path):
                self.dummy_list_widget.addItem(f"文件不存在：{dummy_lock_path}")
                return

            # 读取文件内容并显示
            with open(dummy_lock_path, 'r', encoding='utf-8') as f:
                for line in f.readlines():
                    line = line.strip()
                    if line:
                        self.dummy_list_widget.addItem(line)

        except Exception as e:
            self.dummy_list_widget.clear()
            self.dummy_list_widget.addItem(f"刷新失败：{str(e)}")
            print(traceback.format_exc())
    # -------------------------------------------------------------------------
        
    def addOneLoop(self):
        self.nbLoops += 1  
        self.paramSL += [[0]*9]
        self.list_widgets_per_SL += [[]]
        self.despacito_list +=[[0,0]]
        
        self.labelSL = QtWidgets.QLabel(self)
        self.labelSL.setText("SL "+str(self.nbLoops))
        self.layout.addWidget(self.labelSL,self.nbLoops,0, alignment=QtCore.Qt.AlignVCenter)
        self.layout.setRowMinimumHeight(self.nbLoops, 60)
        
        self.labelParameter = QtWidgets.QLabel(self)
        self.labelParameter.setText("Parameter:")
        self.layout.addWidget(self.labelParameter,self.nbLoops,1, alignment=QtCore.Qt.AlignVCenter)
        
        self.comboParameter = ComboParameter(self,self.nbLoops-1)
        self.layout.addWidget(self.comboParameter,self.nbLoops,2, alignment=QtCore.Qt.AlignVCenter)
        
        self.list_widgets_per_SL[self.nbLoops-1] += [self.labelSL]
        self.list_widgets_per_SL[self.nbLoops-1] += [self.labelParameter]
        self.list_widgets_per_SL[self.nbLoops-1] += [self.comboParameter]  
        
        self.sl_widget.adjustSize()
        
    def whichSwitchLoop1(self,text):
        if text:
            self.indexSwitchLoop1=int(text)-1   
            
    def whichSwitchLoop2(self,text):
        if text:
            self.indexSwitchLoop2=int(text)-1
            
    def switchLoops (self):
        try:
            self.tempParamSL = [[0]*9 for _ in range(self.nbLoops)]
            for i in range(self.nbLoops):
                if i==self.indexSwitchLoop1 :
                    self.tempParamSL[self.indexSwitchLoop2] = self.paramSL[i].copy()
                elif i==self.indexSwitchLoop2:
                    self.tempParamSL[self.indexSwitchLoop1] = self.paramSL[i].copy()
                else:
                    self.tempParamSL[i] = self.paramSL[i].copy()
                    
            self.paramSL_memory = self.tempParamSL
            self.activateComboParameter(self.indexSwitchLoop1)
            self.activateComboParameter(self.indexSwitchLoop2)
        except Exception as e:
            print(f"切换Loop失败：{e}")
            
    def whichRemoveLoop(self,text):
        if text:
            try:
                self.indexRemoveLoop=int(text)-1
            except:
                self.indexRemoveLoop = 0   
            
    def removeLoop(self, index = None):
        try:
            if type(index) != int : 
                index = self.indexRemoveLoop

            if index < 0 or index >= self.nbLoops:
                return
                
            self.nbLoops -=1
            self.paramSL.pop(index)
            self.paramSL_memory = self.paramSL.copy()
            
            for i in range(self.nbLoops):
                if i>=index:
                    self.activateComboParameter(i)
            
            # 清理控件
            if self.nbLoops < len(self.list_widgets_per_SL):
                for widget in reversed(self.list_widgets_per_SL[self.nbLoops]):
                    self.layout.removeWidget(widget)
                    widget.hide()
                    widget.deleteLater()  # 释放内存
                self.list_widgets_per_SL = self.list_widgets_per_SL[:self.nbLoops]
            
            # 强制刷新布局
            self.sl_widget.adjustSize()
        except Exception as e:
            print(f"删除Loop失败：{e}")
            
    def setSLParameters (self):
        self.create_list_params_SL()
        self.setSLParamSignal.emit()
        
    def create_list_params_SL(self):   
        self.list_params_SL = []
        
        for indexloop in range(self.nbLoops):
            key_parameter = self.paramSL[indexloop][0]
            step_index = self.paramSL[indexloop][1]
            channel_index = self.paramSL[indexloop][2]
            scale = self.paramSL[indexloop][3]
            direction = self.paramSL[indexloop][4]
            start_value = float(self.paramSL[indexloop][5]) if self.paramSL[indexloop][5] else 0
            step_value = float(self.paramSL[indexloop][6]) if self.paramSL[indexloop][6] else 0
            nb_steps = self.paramSL[indexloop][7]
            initial_step = self.paramSL[indexloop][8]
                        
            current_superloop = []
            current_superloop.append(key_parameter)
            current_superloop.append(step_index)
            current_superloop.append(channel_index)
            
            if key_parameter == "Blue Frequency" or key_parameter == "Red Frequency":
                for element in self.despacito_list:
                    if element[0] == key_parameter:
                        element[1]=self.list_widgets_per_SL[indexloop][3].isChecked()
            
            if scale == "at will":
                nb_SL_iterations = len(self.paramSL[indexloop][4]) if isinstance(self.paramSL[indexloop][4], list) else 0
                list_to_get = []
                for x in range(nb_SL_iterations):
                    if key_parameter == "Duration Step" or key_parameter == "Delay Generator":
                        list_to_get.append(int(self.paramSL[indexloop][4][x]))
                    elif key_parameter in ["Value AO", "Blue Frequency", "MW Generator 1", "Addressing offset_x","Addressing offset_y",
                                         "MW Generator 2", "Dummy", "Freq AWG", "Raman frequency",
                                         "Raman modulation", "Vx", "Vy", "Vz", "V1offset(V001)","V2offset(V011)","V3offset(V000)","V4offset(V010)","V5offset(V100)","V6offset(V110)","V7offset(V101)","V8offset(V111)","Raman FRE", "Red Frequency","Raman amplitude","raman_repump FRE","raman_repump AOM(amp)",
                                         "Push for OP fre","Optical Pumping amp","Optical Pumping fre","Push for OP amp",
                                         "RB1 fre","RB1 amp","RB2 fre","RB2 amp","RB3 fre","RB3 amp","RB1 FSK carrier","RB1 FSK hop","freezing pulse freq","freezing pulse amp"]:
                        list_to_get.append(float(self.paramSL[indexloop][4][x]))
            
            elif scale == "at will better":
                list_to_get = []
                namespace = {'list_to_get': []}
                text_code = self.paramSL[indexloop][4]
                parts = [p for p in text_code.split('"') if p.strip()]
                lines = [part.rstrip(',') for part in parts]
                code_to_run = '\n'.join(lines)
                exec(code_to_run, namespace)
                list_to_get = namespace.get('list_to_get', [])
                nb_SL_iterations = len(list_to_get)
                print("list_to_get",list_to_get)
                
            elif key_parameter == "State DO":
                nb_SL_iterations = 2
                if int(start_value) == 0:
                    list_to_get = [0,1]
                else:
                    list_to_get = [1,0]
                    
            elif key_parameter == "Selected rois":
                selected_rois_list = []
                input_str = getattr(self, 'editor_list_rois', QtWidgets.QTextEdit()).toPlainText()
                
                try:
                    namespace = {'selected_rois_list': selected_rois_list}
                    exec(input_str, namespace)
                except Exception as e:
                    print("Error", str(e))
                
                list_to_get = selected_rois_list
                nb_SL_iterations =len(selected_rois_list)
                    
            else :
                nb_SL_iterations = nb_steps - initial_step
                list_to_get = []
                for x in range(initial_step,nb_steps):
                    increment = 0
                    param_value = 0
                    
                    if direction== "from left":
                        increment = x
                    elif direction=="from right":
                        increment = -x
                    elif direction=="from middle":
                        if x%2 == 0:
                            increment = -x/2
                        else:
                            increment = x//2 +1
                
                    if scale == "linear scale":
                        param_value = start_value + increment * step_value
                    elif scale == "log scale":
                        param_value = start_value*(step_value)**increment
                        
                    if key_parameter == "Duration Step" or key_parameter == "Delay Generator":
                        list_to_get.append(int(param_value))
                    elif key_parameter in ["Value AO", "Blue Frequency", "MW Generator 1", "MW Generator 2",
                                         "Dummy", "Freq AWG", "Red Frequency", "MW Carrier", "Raman frequency","Addressing offset_x","Addressing offset_y",
                                         "Raman modulation", "Vx", "Vy", "Vz", "V1offset(V001)","V2offset(V011)","V3offset(V000)","V4offset(V010)","V5offset(V100)","V6offset(V110)","V7offset(V101)","V8offset(V111)","Raman FRE","Raman amplitude","raman_repump FRE","raman_repump AOM(amp)",
                                         "Push for OP fre","Optical Pumping fre","Optical Pumping amp","Push for OP amp",
                                         "RB1 fre","RB1 amp","RB2 fre","RB2 amp","RB3 fre","RB3 amp","RB1 FSK carrier","RB1 FSK hop","freezing pulse freq","freezing pulse amp"]:
                        list_to_get.append(float(param_value))
            
            current_superloop.append(nb_SL_iterations)
            current_superloop.append(list_to_get)  
            self.list_params_SL.append(current_superloop)

    def eraseSL (self):
        self.eraseSLSignal.emit()
        
    def create_SL_window (self):
        N = self.nbLoops
        for i in range(N):
            self.removeLoop(index = i)
        
        self.paramSL_memory = getattr(self.parent, 'paramSL', [])
        self.nbLoops_memory = len(self.paramSL_memory)
        
        self.nbLoops = 0
        for i in range(self.nbLoops_memory):
            self.addOneLoop()
            self.activateComboParameter(i)
            
        self.setSLParameters()
            
    def activateComboParameter(self,indexloop):
        try:
            comboParameter = self.list_widgets_per_SL[indexloop][2]
            memory = self.paramSL_memory[indexloop]
            
            comboParameter.onActivatedParameter(memory[0])
        
            if memory[0] not in ["Blue Frequency", "MW Generator 1", "MW Generator 2", "Dummy",
                               "Freq AWG", "Red Frequency", "MW Carrier", "Raman frequency","Addressing offset_x","Addressing offset_y",
                               "Raman modulation", "Vx", "Vy", "Vz","V1offset(V001)","V2offset(V011)","V3offset(V000)","V4offset(V010)","V5offset(V100)","V6offset(V110)","V7offset(V101)","V8offset(V111)","Raman FRE","Raman AMP","Raman amplitude","raman_repump FRE","raman_repump AOM(amp)",
                               "Push for OP fre","Optical Pumping fre","Optical Pumping amp","Push for OP amp",
                               "RB1 fre","RB1 amp","RB2 fre","RB2 amp","RB3 fre","RB3 amp","RB1 FSK carrier","RB1 FSK hop","freezing pulse freq","freezing pulse amp"]:
                comboParameter.whichStep(str(memory[1]))
            
            if memory[0] in ["State DO", "Value AO", "Delay Generator"]:
                comboParameter.whichChannel(str(memory[2]))
            
            if memory[0] == "State DO":
                comboParameter.whichStartValue(str(memory[5]))
            
            if memory[0] != "State DO":
                comboParameter.onActivatedScale(str(memory[3]))
                if memory[3] in "at will":
                    comboParameter.write_list_of_values(memory[4])
                elif memory[3] in "at will better":
                    comboParameter.write_code_in_box(memory[4])
                else:
                    comboParameter.onActivatedDirection(str(memory[4]))
                    comboParameter.whichStartValue(str(memory[5]))
                    comboParameter.whichStepValue(str(memory[6]))
                    comboParameter.whichNbStep(str(memory[7]))
                    if len(memory) >= 9:              
                        comboParameter.whichInitialStep(str(memory[8]))
        except Exception as e:
            print(f"激活ComboParameter失败：{e}")
                
                
            
class ComboParameter (QtWidgets.QComboBox):
    def __init__(self,parent,indexloop):
        QtWidgets.QComboBox.__init__(self,parent)
        
        self.parent = parent
        self.indexloop = indexloop
        
        self.list_parameter = [
            "Duration Step",
            "State DO",
            "Value AO",
            "Blue Frequency",
            "Delay Generator",
            "MW Generator 1",
            "MW Generator 2",
            "Dummy", 
            "Freq AWG",
            "Red Frequency",
            "MW Carrier",
            "Raman frequency",
            "Raman amplitude",
            "Raman modulation",
            "raman_repump FRE",
            "raman_repump AOM(amp)",
            "Vx",
            "Vy",
            "Vz",
            "V1offset(V001)",
            "V2offset(V011)",
            "V3offset(V000)",
            "V4offset(V010)",
            "V5offset(V100)",
            "V6offset(V110)",
            "V7offset(V101)",
            "V8offset(V111)",
            "Selected rois",
            "Raman FRE",
            "Raman AMP",
            "Push for OP fre",
            "Optical Pumping amp",
            "Push for OP amp",
            "Optical Pumping fre",
            "RB1 fre",
            "RB1 amp",
            "RB2 fre",
            "RB2 amp",
            "RB3 fre",
            "RB3 amp",
            "Addressing offset_x",
            "Addressing offset_y",
            "RB1 FSK carrier",
            "RB1 FSK hop",
            "freezing pulse freq",
            "freezing pulse amp"
            ]
        self.list_scale = [
            "linear scale",
            "log scale",
            "at will",
            "at will better"  # 新增迭代模式
            ]
        self.list_direction = [
            "from left",
            "from right",
            "from middle"
            ]

        self.addItem("Choose")        
        for parameter in self.list_parameter:
            self.addItem(parameter)
            
        self.activated[str].connect(self.onActivatedParameter)
        
    def onActivatedParameter (self,text):
        self.clean_layout_SL()
        
        for index,parameter in enumerate(self.list_parameter):
            if text == parameter:
                self.setCurrentIndex(index+1)

        self.parent.paramSL[self.indexloop]=["0"]*9
        self.parent.paramSL[self.indexloop][7]=1
        self.parent.paramSL[self.indexloop][8]=0
        self.parent.paramSL[self.indexloop][0] = text
        self.key_parameter = text
        
        if self.key_parameter == "State DO":
            self.parent.paramSL[self.indexloop][7] = 2
       
        if self.key_parameter not in ["Selected rois", "Blue Frequency", "MW Generator 1", "MW Generator 2",
                                    "Dummy", "Freq AWG", "Red Frequency", "MW Carrier", "Raman frequency","Addressing offset_x","Addressing offset_y",
                                    "Raman modulation", "Vx", "Vy", "Vz", "V1offset(V001)","V2offset(V011)","V3offset(V000)","V4offset(V010)","V5offset(V100)","V6offset(V110)","V7offset(V101)","V8offset(V111)","Raman FRE","Raman AMP","Raman amplitude","raman_repump FRE","raman_repump AOM(amp)",
                                    "Push for OP fre","Optical Pumping fre","Optical Pumping amp","Push for OP amp",
                                    "RB1 fre","RB1 amp","RB2 fre","RB2 amp","RB3 fre","RB3 amp","RB1 FSK carrier","RB1 FSK hop","freezing pulse freq","freezing pulse amp"]:
            self.labelStep = QtWidgets.QLabel(self)
            if self.key_parameter != "Delay Generator":
                self.labelStep.setText("Step n°")
            else:
                self.labelStep.setText("DG n°")
            self.parent.layout.addWidget(self.labelStep,self.indexloop+1,3)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.labelStep]
            self.leStep = QtWidgets.QLineEdit(self)
            self.leStep.textChanged[str].connect(self.whichStep)
            self.parent.layout.addWidget(self.leStep,self.indexloop+1,4)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.leStep] 
            
        if self.key_parameter in ["State DO", "Value AO", "Delay Generator"]:
            self.labelChannel = QtWidgets.QLabel(self)
            self.labelChannel.setText("Channel n°")
            self.parent.layout.addWidget(self.labelChannel,self.indexloop+1,5)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.labelChannel]
            self.leChannel = QtWidgets.QLineEdit(self)
            self.leChannel.textChanged[str].connect(self.whichChannel)
            self.parent.layout.addWidget(self.leChannel,self.indexloop+1,6)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.leChannel]
            
        if self.key_parameter in ["Blue Frequency", "Red Frequency"]:
            self.parent.despacito_list[self.indexloop] =[self.key_parameter,0]
            self.despacitoChkbx = QtWidgets.QCheckBox("Despacito")
            self.despacitoChkbx.setStyleSheet('QCheckBox {color : blue; font: bold}')
            self.parent.layout.addWidget(self.despacitoChkbx,self.indexloop+1,3)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.despacitoChkbx]
            
            
        if self.key_parameter == "State DO":        
            self.labelStartValue = QtWidgets.QLabel(self)
            self.labelStartValue.setText("Start Value:")
            self.parent.layout.addWidget(self.labelStartValue,self.indexloop+1,7)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.labelStartValue]        
            self.leStartValue = QtWidgets.QLineEdit(self)
            self.leStartValue.textChanged[str].connect(self.whichStartValue)
            self.parent.layout.addWidget(self.leStartValue,self.indexloop+1,8)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.leStartValue]
        
        elif self.key_parameter == "Selected rois":
            self.editor_label_rois = QtWidgets.QLabel(self)
            self.editor_label_rois.setText("List of list of selected atoms\n(each list of selected rois should be an np.array)")
            self.parent.layout.addWidget(self.editor_label_rois,self.indexloop+1,7)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.editor_label_rois]
            self.parent.editor_list_rois = QtWidgets.QTextEdit(self)
            self.parent.layout.addWidget(self.parent.editor_list_rois,self.indexloop+1,8)
            self.parent.editor_list_rois.setMinimumWidth(400)  # 改为最小宽度
            self.parent.list_widgets_per_SL[self.indexloop] += [self.parent.editor_list_rois]
            self.parent.editor_list_rois.setText("""import numpy as np
            
# selected_rois_list will be send to detektor, and is already defined
            
roi = np.array([True]*5)
for i in range(5):
    roi_temp = np.copy(roi)
    roi_temp[i] = False
    selected_rois_list.append(roi_temp)
            """)
            
        else:
            self.comboScale = QtWidgets.QComboBox(self)
            self.comboScale.addItem("Choose")
            for scale in self.list_scale:
                self.comboScale.addItem(scale)
            self.comboScale.activated[str].connect(self.onActivatedScale)
            self.parent.layout.addWidget(self.comboScale,self.indexloop+1,7)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.comboScale]
            
            self.oninitialization_scale()
        
        
    def whichStep(self,text):
        if text:
            self.parent.paramSL[self.indexloop][1]= text
            self.leStep.setText(text)
            
        
    def whichChannel(self,text):
        if text:
            self.parent.paramSL[self.indexloop][2]= text
            self.leChannel.setText(text)
            
    
    def onActivatedScale (self,text):
        self.clean_layout_from_scale()
        
        self.parent.paramSL[self.indexloop][3] = text
        for index,scale in enumerate(self.list_scale):
            if text == scale:                
                self.comboScale.setCurrentIndex(index+1)
                
        if text == "at will":
            self.editor_label = QtWidgets.QLabel(self)
            self.editor_label.setText("List of values")
            self.parent.layout.addWidget(self.editor_label,self.indexloop+1,8)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.editor_label]            
            self.editor_list = QtWidgets.QTextEdit(self)
            self.editor_list.textChanged.connect(self.edit_list)
            self.parent.layout.addWidget(self.editor_list,self.indexloop+1,9)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.editor_list]
            
        elif text == "at will better":
            self.editor_label = QtWidgets.QLabel(self)
            self.editor_label.setText("Python code (generate list_to_get)")
            self.parent.layout.addWidget(self.editor_label, self.indexloop+1, 8, 1, 2)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.editor_label]           
            
            # 代码编辑框（优化尺寸）
            self.editor_list = QtWidgets.QTextEdit(self)
            self.editor_list.setToolTip("请输入生成列表的Python代码，结果需存入list_to_get变量")
            self.editor_list.setMinimumWidth(400)
            self.editor_list.setMaximumHeight(200)  # 改为最大高度
            self.editor_list.setStyleSheet("font-family: monospace; border: 1px solid #ccc;")
            self.parent.layout.addWidget(self.editor_list, self.indexloop+1, 8, 1, 3)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.editor_list]
            
            # 默认代码示例
            self.editor_list.setText("""import numpy as np
# create the list of values and set to list_to_get
list_to_get = np.sin(np.linspace(0, 2*np.pi, 20)).tolist()  # example--sin function""")
            
            # Python语法高亮
            import re
            class _PyHighlighter(QtGui.QSyntaxHighlighter):
                def __init__(self, parent):
                    super().__init__(parent)
                    self.styles = {
                        'keyword': QtGui.QTextCharFormat(),
                        'string': QtGui.QTextCharFormat(),
                        'comment': QtGui.QTextCharFormat(),
                        'function': QtGui.QTextCharFormat()
                    }
                    self.styles['keyword'].setForeground(QtGui.QColor("#0000FF"))
                    self.styles['keyword'].setFontWeight(QtGui.QFont.Bold)
                    self.styles['string'].setForeground(QtGui.QColor("#008000"))
                    self.styles['comment'].setForeground(QtGui.QColor("#808080"))
                    self.styles['comment'].setFontItalic(True)
                    self.styles['function'].setForeground(QtGui.QColor("#C25600"))
                    self.styles['function'].setFontWeight(QtGui.QFont.Bold)
                    
                    self.rules = [
                        (r'\b(False|None|True|and|as|assert|async|await|break|class|continue|def|del|elif|else|except|finally|for|from|global|if|import|in|is|lambda|nonlocal|not|or|pass|raise|return|try|while|with|yield)\b', 'keyword'),
                        (r'"[^"]*"|'r"'[^']*'", 'string'),
                        (r'#.*$', 'comment'),
                        (r'\b[a-zA-Z_][a-zA-Z0-9_]*\s*\(', 'function')
                    ]
                    self.compiled_rules = [(re.compile(pat), self.styles[sty]) for pat, sty in self.rules]
                
                def highlightBlock(self, text):
                    for pat, fmt in self.compiled_rules:
                        for match in pat.finditer(text):
                            self.setFormat(match.start(), match.end()-match.start(), fmt)
            
            self.highlighter = _PyHighlighter(self.editor_list.document())
            
            # 运行按钮
            self.show_button = QtWidgets.QPushButton("Show")
            self.show_button.setToolTip("运行代码生成列表")
            self.show_button.clicked.connect(self.run_code)
            self.show_button.setFixedWidth(80)
            self.parent.layout.addWidget(self.show_button, self.indexloop+1, 11)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.show_button]
            
            # 绘图区域（改为最小/最大尺寸）
            self.figure = Figure(figsize=(6, 3), dpi=100)
            self.figure.set_tight_layout(True)
            self.canvas = FigureCanvas(self.figure)
            self.canvas.setParent(self.parent)
            self.canvas.setMinimumWidth(450)
            self.canvas.setMaximumHeight(200)
            self.parent.layout.addWidget(self.canvas, self.indexloop+1, 12, 1, 4)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.canvas]
            # 调整行最小高度
            self.parent.layout.setRowMinimumHeight(self.indexloop+1, 250)
            
        else:
            self.comboDirection = QtWidgets.QComboBox(self)
            self.comboDirection.addItem("Choose")
            for direction in self.list_direction:
                self.comboDirection.addItem(direction)
            self.comboDirection.activated[str].connect(self.onActivatedDirection)
            self.parent.layout.addWidget(self.comboDirection,self.indexloop+1,8)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.comboDirection]
            
            self.labelStartValue = QtWidgets.QLabel(self)
            self.labelStartValue.setText("Start Value:")
            self.parent.layout.addWidget(self.labelStartValue,self.indexloop+1,9)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.labelStartValue]        
            self.leStartValue = QtWidgets.QLineEdit(self)
            self.leStartValue.textChanged[str].connect(self.whichStartValue)
            self.parent.layout.addWidget(self.leStartValue,self.indexloop+1,10)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.leStartValue]
            
            self.labelStepValue = QtWidgets.QLabel(self)
            self.labelStepValue.setText("Step Value:")
            self.parent.layout.addWidget(self.labelStepValue,self.indexloop+1,11)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.labelStepValue]
            self.leStepValue = QtWidgets.QLineEdit(self)
            self.leStepValue.textChanged[str].connect(self.whichStepValue)
            self.parent.layout.addWidget(self.leStepValue,self.indexloop+1,12)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.leStepValue]
            
            self.labelNbStep = QtWidgets.QLabel(self)
            self.labelNbStep.setText("Nb Steps:")
            self.parent.layout.addWidget(self.labelNbStep,self.indexloop+1,13)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.labelNbStep]
            self.leNbStep = QtWidgets.QLineEdit(self)
            self.leNbStep.textChanged[str].connect(self.whichNbStep)
            self.parent.layout.addWidget(self.leNbStep,self.indexloop+1,14)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.leNbStep]
            
            self.labelInitialStep = QtWidgets.QLabel(self)
            self.labelInitialStep.setText("Initial Step:")
            self.parent.layout.addWidget(self.labelInitialStep,self.indexloop+1,15)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.labelInitialStep]
            self.leInitialStep = QtWidgets.QLineEdit(self)
            self.leInitialStep.textChanged[str].connect(self.whichInitialStep)
            self.parent.layout.addWidget(self.leInitialStep,self.indexloop+1,16)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.leInitialStep]
            
            self.oninitialization_values()
    
    def run_code(self):
        try:
            # 获取代码并执行
            code = self.editor_list.toPlainText()
            namespace = {'list_to_get': []}
            exec(code, namespace)
            generated_list = namespace.get('list_to_get', [])
            
            # 验证生成的是否为列表
            if not isinstance(generated_list, list):
                raise ValueError("代码必须生成一个列表并赋值给list_to_get变量")
                
            # 存储生成的列表并绘图
            text_code =  ''.join([f'"{line}",' for line in code.splitlines()])
            self.parent.paramSL[self.indexloop][4] = text_code
            self.plot_data(generated_list)
            QtWidgets.QMessageBox.information(self, "成功", f"已生成包含{len(generated_list)}个元素的列表")
            
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "代码执行错误", f"错误: {str(e)}")

    def plot_data(self, data_list):
        #清除当前图表
        self.canvas.figure.clf()
        
        # 处理空数据情况
        if not data_list:
            ax = self.canvas.figure.add_subplot(111)
            ax.text(0.5, 0.5, "无数据可绘制", ha='center', va='center', transform=ax.transAxes)
            self.canvas.draw()
            return
            
        # 尝试将数据转换为数值类型
        try:
            data = np.array([float(x) for x in data_list])
        except ValueError:
            ax = self.canvas.figure.add_subplot(111)
            ax.text(0.5, 0.5, "数据必须为数值类型", ha='center', va='center', transform=ax.transAxes)
            self.canvas.draw()
            return
        
        # 创建子图并绘图
        ax = self.canvas.figure.add_subplot(111)
        ax.plot(range(len(data)), data, 'o-', markersize=4, linewidth=1)
        
        # 设置图表属性
        ax.set_xlabel('number')
        ax.set_ylabel('value')
        ax.set_title('iterative parameter')
        ax.grid(axis='x', linewidth=1, linestyle='--', alpha=0.7)
        
        # 调整布局并刷新画布
        self.canvas.figure.tight_layout()
        self.canvas.draw()

    def oninitialization_scale(self):
        local_scale = 1  # linear
        local_scale_text = "linear scale"
        local_key_parameter = self.parent.paramSL[self.indexloop][0]
        
        if local_key_parameter in ["Duration Step", "State DO", "Value AO", "Blue Frequency",
                                 "Delay Generator", "MW Generator 1", "MW Generator 2", "Dummy",
                                 "Freq AWG", "Red Frequency", "MW Carrier", "Raman frequency","Addressing offset_x","Addressing offset_y",
                                 "Raman modulation", "Vx", "Vy", "Vz", "V1offset(V001)","V2offset(V011)","V3offset(V000)","V4offset(V010)","V5offset(V100)","V6offset(V110)","V7offset(V101)","V8offset(V111)","Raman FRE","Raman AMP","Raman amplitude","raman_repump FRE","raman_repump AOM(amp)",
                                 "Push for OP fre","Optical Pumping fre","Optical Pumping amp","Push for OP amp",
                                 "RB1 fre","RB1 amp","RB2 fre","RB2 amp","RB3 fre","RB3 amp","RB1 FSK carrier","RB1 FSK hop","freezing pulse freq","freezing pulse amp"]:
            self.comboScale.setCurrentIndex(local_scale)
            self.onActivatedScale(local_scale_text)
            
    #功能添加，取消硬编码仪器位置
    def get_instru_index_by_name(self, target_instru_name):
        try:
            add_instru_window = getattr(self.parent.parent, 'addInstrumentsWindow', None)
            if not add_instru_window:
                return -1
            param_instru = getattr(add_instru_window, "paramInstru", [])
            
            for idx, instru_info in enumerate(param_instru):
                if isinstance(instru_info, list) and len(instru_info) > 0:
                    current_name = str(instru_info[0]).strip()
                    if current_name.lower() == target_instru_name.lower():
                        return idx
            
            print(f"未找到仪器：{target_instru_name}（paramInstru共{len(param_instru)}项）")
            return -1
    
        except Exception as e:
            print(f"查找仪器索引失败：{str(e)}")
            return -1    
        
    def oninitialization_values(self):
        local_direction = 1  # left
        local_direction_text = "from left"
        local_key_parameter = self.parent.paramSL[self.indexloop][0]
        local_stepsize = 1
        local_nbstep = 1000
        local_initialstep = 0
        
        param_mapping = {
            "Duration Step": None,
            "State DO": None,
            "Value AO": None,
            "Blue Frequency": local_key_parameter,
            "Delay Generator": None,
            "MW Generator 1": local_key_parameter,
            "MW Generator 2": local_key_parameter,
            "Dummy": None,
            "Freq AWG": None,
            "Red Frequency": local_key_parameter,
            "MW Carrier": local_key_parameter,
            "Raman frequency": local_key_parameter,
            "Raman amplitude": local_key_parameter,
            "Raman": local_key_parameter,
            "Raman FRE": local_key_parameter,
            "Raman modulation": None,
            "Vx": local_key_parameter,
            "Vy": local_key_parameter,
            "Vz": local_key_parameter,
            "V1offset(V001)": "V1offset(V001)",
            "V2offset(V011)": "V2offset(V011)",
            "V3offset(V000)": "V3offset(V000)",
            "V4offset(V010)": "V4offset(V010)",
            "V5offset(V100)": "V5offset(V100)",
            "V6offset(V110)": "V6offset(V110)",
            "V7offset(V101)": "V7offset(V101)",
            "V8offset(V111)": "V8offset(V111)",
            "Push for OP fre": local_key_parameter,
            "Optical Pumping amp": local_key_parameter,
            "Optical Pumping fre": local_key_parameter,
            "Push for OP amp": local_key_parameter,
            "RB1 fre": local_key_parameter,
            "raman_repump FRE": local_key_parameter,
            "RB1 amp": local_key_parameter,
            "raman_repump AOM(amp)": local_key_parameter,
            "RB1 FSK carrier": local_key_parameter,
            "RB1 FSK hop": local_key_parameter,
            "RB2 fre": local_key_parameter,
            "RB2 amp": local_key_parameter,
            "RB3 fre": local_key_parameter,
            "RB3 amp": local_key_parameter,
            "Addressing offset_x": local_key_parameter,
            "Addressing offset_y": local_key_parameter,
            "freezing pulse freq": local_key_parameter,
            "freezing pulse amp": local_key_parameter
        }
        
        self.comboDirection.setCurrentIndex(local_direction)
        self.leNbStep.setText(str(local_nbstep))
        self.leInitialStep.setText(str(local_initialstep))
        self.onActivatedDirection(local_direction_text)
        
        instru_name = param_mapping.get(local_key_parameter)
        if instru_name:
            instru_index = self.get_instru_index_by_name(instru_name)
            if instru_index >= 0:
                try:
                    start_val = self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]
                    self.leStartValue.setText(str(start_val))
                    self.leStepValue.setText(str(local_stepsize))
                except:
                    pass

    def onActivatedDirection (self,text):
        self.parent.paramSL[self.indexloop][4] = text
        for index,direction in enumerate(self.list_direction):
            if text == direction:                
                self.comboDirection.setCurrentIndex(index+1)
                
    def edit_list(self):
        message = self.editor_list.toPlainText()
        print("message=",message)
        self.parent.paramSL[self.indexloop][4] = message.split('\n')
        
    def write_list_of_values(self,list_of_values):
        if not list_of_values:
            return
        message = '\n'.join(list_of_values)
        self.editor_list.setText(message)
        
    def write_code_in_box(self, code_in_box):
        if code_in_box:
            self.editor_list.setText(code_in_box)

    def whichStartValue(self,text):
        if text:
            self.parent.paramSL[self.indexloop][5]=text
            self.leStartValue.setText(text)
            
    def whichStepValue(self,text):
        if text:
            self.parent.paramSL[self.indexloop][6]=text
            self.leStepValue.setText(text)
   
    def whichNbStep(self,text):
        if text:
            try:
                val = int(text)
                if val <= 0:
                    val = 1
                self.parent.paramSL[self.indexloop][7] = val
                self.leNbStep.setText(str(val))
                initial_step = self.parent.paramSL[self.indexloop][8]
                if initial_step >= val:
                    self.whichInitialStep(str(val-1))
            except:
                pass

    def whichInitialStep(self,text):
        if text:
            try:
                val = int(text)
                nb_steps = self.parent.paramSL[self.indexloop][7]
                if val >= nb_steps:
                    val = nb_steps - 1 if nb_steps > 0 else 0
                self.parent.paramSL[self.indexloop][8] = val
                self.leInitialStep.setText(str(val))
            except:
                pass

    def clean_layout_SL(self):
        try:
            for widget in reversed(self.parent.list_widgets_per_SL[self.indexloop][3:]):
                self.parent.layout.removeWidget(widget)
                widget.hide()
                widget.deleteLater()
            self.parent.list_widgets_per_SL[self.indexloop] = self.parent.list_widgets_per_SL[self.indexloop][:3]
        except:
            pass

    def clean_layout_from_scale(self):
        try:
            widget_to_remove_index = {
                "Duration Step": 6,
                "MW Generator 1": 4,
                "MW Generator 2": 4,
                "Dummy": 4,
                "Freq AWG": 4,
                "MW Carrier": 4,
                "Raman frequency": 4,
                "Raman modulation": 4,
                "Vx": 4,
                "Vy": 4,
                "Vz": 4,
                "V1offset(V001)": 4,
                "V2offset(V011)": 4,
                "V3offset(V000)": 4,
                "V4offset(V010)": 4,
                "V5offset(V100)": 4,
                "V6offset(V110)": 4,
                "V7offset(V101)": 4,
                "V8offset(V111)": 4,
                "Raman FRE": 4,
                "Raman AMP": 4,
                "Raman amplitude": 4,
                "Blue Frequency": 5,
                "Red Frequency": 5,
                "Push for OP fre": 5,
                "Optical Pumping fre": 5,
                "Optical Pumping amp": 5,
                "Push for OP amp": 5,
                "raman_repump FRE": 5,
                "raman_repump AOM(amp)": 5,
                "RB1 fre": 5,
                "RB1 amp": 5,
                "RB2 fre": 5,
                "RB2 amp": 5,
                "RB3 fre": 5,
                "RB3 amp": 5,
                "Addressing offset_x": 5,
                "Addressing offset_y": 5,
                "RB1 FSK carrier": 5,
                "RB1 FSK hop": 5,
                "freezing pulse freq":5,
                "freezing pulse amp":5,
                "Value AO": 8,
                "Delay Generator": 8
            }.get(self.key_parameter, 4)

            for widget in reversed(self.parent.list_widgets_per_SL[self.indexloop][widget_to_remove_index:]):
                self.parent.layout.removeWidget(widget)
                widget.hide()
                widget.deleteLater()
            self.parent.list_widgets_per_SL[self.indexloop] = self.parent.list_widgets_per_SL[self.indexloop][:widget_to_remove_index]
        except:
            pass

# 测试代码（用于验证功能）
if __name__ == "__main__":
    import sys
    app = QtWidgets.QApplication(sys.argv)
    main_window = QtWidgets.QMainWindow()
    tab_widget = QtWidgets.QTabWidget()
    tab = QtWidgets.QWidget()
    tab_widget.addTab(tab, "Loops")
    main_window.setCentralWidget(tab_widget)
    
    # 模拟parent对象
    class MockParent:
        def __init__(self):
            self.dirnameforDummyLock = ""
            self.paramSL = []
            self.addInstrumentsWindow = MockAddInstruments()
    
    class MockAddInstruments:
        def __init__(self):
            self.paramInstru = [["Blue Frequency", 100.0], ["Red Frequency", 200.0]]
    
    parent = MockParent()
    loop_window = AddLoopsWindow(parent, tab)
    
    main_window.show()
    sys.exit(app.exec_())