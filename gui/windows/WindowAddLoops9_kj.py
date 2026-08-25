# -*- coding: utf-8 -*-
"""
Created on Mon Nov 21 14:34:54 2016

@author: CHADOQ
"""
from PyQt5 import QtWidgets, QtCore, QtGui
import numpy as np
import matplotlib
#matplotlib.use('Qt5Agg')  # 使用Qt5作为后端
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
import matplotlib.pyplot as plt

class AddLoopsWindow (QtWidgets.QWidget):
    
    setSLParamSignal = QtCore.pyqtSignal()
    eraseSLSignal = QtCore.pyqtSignal()
    
    def __init__(self,parent,tab):
        QtWidgets.QWidget.__init__(self)
        
        self.parent = parent
        
        #Tab where to put the loop windows
        self.tab = tab
        
        self.creationInterface()
        
    def creationInterface (self):
        self.setWindowTitle("Add Loops")
        self.layout = QtWidgets.QGridLayout()
        
        # 设置列拉伸因子，确保图表区域有足够空间
        for col in range(15):
            self.layout.setColumnStretch(col, 1)
        self.layout.setColumnStretch(11, 3)
        self.layout.setColumnStretch(12, 3)
        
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
        
        self.paramSL = []
        self.despacito_list = []
        self.list_widgets_per_SL = []
        self.nbLoops = 0

        self.tab.setLayout(self.layout)
        
    def addOneLoop(self):
        self.nbLoops += 1  
        self.paramSL += [[0]*9]
        self.list_widgets_per_SL += [[]]
        self.despacito_list +=[[0,0]]
        
        self.labelSL = QtWidgets.QLabel(self)
        self.labelSL.setText("SL "+str(self.nbLoops))
        self.layout.addWidget(self.labelSL,self.nbLoops,0)
        
        self.labelParameter = QtWidgets.QLabel(self)
        self.labelParameter.setText("Parameter:")
        self.layout.addWidget(self.labelParameter,self.nbLoops,1)
        
        self.comboParameter = ComboParameter(self,self.nbLoops-1)
        self.layout.addWidget(self.comboParameter,self.nbLoops,2)
        
        self.list_widgets_per_SL[self.nbLoops-1] += [self.labelSL]
        self.list_widgets_per_SL[self.nbLoops-1] += [self.labelParameter]
        self.list_widgets_per_SL[self.nbLoops-1] += [self.comboParameter]  
        
    def whichSwitchLoop1(self,text):
        if text:
            self.indexSwitchLoop1=int(text)-1   
            
    def whichSwitchLoop2(self,text):
        if text:
            self.indexSwitchLoop2=int(text)-1
            
    def switchLoops (self):
        self.tempParamSL = [[0]*9]*(self.nbLoops)
        for i in range(self.nbLoops):
            if i==self.indexSwitchLoop1 :
                self.tempParamSL[self.indexSwitchLoop2] = self.paramSL[i]
            elif i==self.indexSwitchLoop2:
                self.tempParamSL[self.indexSwitchLoop1] = self.paramSL[i]
            else:
                self.tempParamSL[i]=self.paramSL[i]
                
        self.paramSL_memory = self.tempParamSL
        self.activateComboParameter(self.indexSwitchLoop1)
        self.activateComboParameter(self.indexSwitchLoop2)
        
    def whichRemoveLoop(self,text):
        if text:
            self.indexRemoveLoop=int(text)-1   
            
    def removeLoop(self, index = None):
        if type(index) != int : 
            index = self.indexRemoveLoop

        self.nbLoops -=1
        self.paramSL.pop(index)
        self.paramSL_memory = self.paramSL
        
        for i in range(self.nbLoops):
            if i>=self.indexRemoveLoop:
                self.activateComboParameter(i)
        
        self.list_widgets_per_SL[self.nbLoops][2].clean_layout_SL()
        for widget in reversed(self.list_widgets_per_SL[self.nbLoops]):
            self.layout.removeWidget(widget)
            widget.hide()
        self.list_widgets_per_SL = self.list_widgets_per_SL[:self.nbLoops]
        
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
                    elif key_parameter in ["Value AO", "Blue Frequency", "MW Generator 1", 
                                         "MW Generator 2", "Dummy", "Freq AWG", "Raman frequency",
                                         "Raman modulation", "Vx", "Vy", "Vz", "Raman FRE", "Red Frequency","Raman amplitude","raman_repump FRE","raman_repump AOM(amp)",
                                         "Push for OP fre","Optical Pumping amp","Optical Pumping fre","Push for OP amp",
                                         "RB1 fre","RB1 amp","RB2 fre","RB2 amp","RB3 fre","RB3 amp","RB1 FSK carrier","RB1 FSK hop"]:
                        list_to_get.append(float(self.paramSL[indexloop][4][x]))
            
            elif scale == "at will better":
                list_to_get = []
                namespace = {'list_to_get': []}
                text_code = self.paramSL[indexloop][4]
                parts = [p for p in text_code.split('"') if p.strip()]
                # 去除每个部分末尾的逗号
                lines = [part.rstrip(',') for part in parts]
                # 用换行符连接恢复原始格式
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
                input_str = self.editor_list_rois.toPlainText()
                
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
                                         "Dummy", "Freq AWG", "Red Frequency", "MW Carrier", "Raman frequency",
                                         "Raman modulation", "Vx", "Vy", "Vz", "Raman FRE","Raman amplitude","raman_repump FRE","raman_repump AOM(amp)",
                                         "Push for OP fre","Optical Pumping fre","Optical Pumping amp","Push for OP amp",
                                         "RB1 fre","RB1 amp","RB2 fre","RB2 amp","RB3 fre","RB3 amp","RB1 FSK carrier","RB1 FSK hop"]:
                        list_to_get.append(float(param_value))
                        #print("aaaaa"+str(float(param_value)))
            
            current_superloop.append(nb_SL_iterations)
            current_superloop.append(list_to_get)  
            self.list_params_SL.append(current_superloop)

    def eraseSL (self):
        self.eraseSLSignal.emit()
        
    def create_SL_window (self):
        N = self.nbLoops
        for i in range(N):
            self.removeLoop(index = i)
        
        self.paramSL_memory = self.parent.paramSL
        self.nbLoops_memory = len(self.paramSL_memory)
        
        self.nbLoops = 0
        for i in range(self.nbLoops_memory):
            self.addOneLoop()
            self.activateComboParameter(i)
            
        self.setSLParameters()
            
    def activateComboParameter(self,indexloop):
        comboParameter = self.list_widgets_per_SL[indexloop][2]
        memory = self.paramSL_memory[indexloop]
        
        comboParameter.onActivatedParameter(memory[0])
        #print(memory)
    
        if memory[0] not in ["Blue Frequency", "MW Generator 1", "MW Generator 2", "Dummy", 
                           "Freq AWG", "Red Frequency", "MW Carrier", "Raman frequency",
                           "Raman modulation", "Vx", "Vy", "Vz","Raman FRE","Raman AMP","Raman amplitude","raman_repump FRE","raman_repump AOM(amp)",
                           "Push for OP fre","Optical Pumping fre","Optical Pumping amp","Push for OP amp",
                           "RB1 fre","RB1 amp","RB2 fre","RB2 amp","RB3 fre","RB3 amp","RB1 FSK carrier","RB1 FSK hop"]:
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
            "RB1 FSK carrier",
            "RB1 FSK hop"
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
                                    "Dummy", "Freq AWG", "Red Frequency", "MW Carrier", "Raman frequency",
                                    "Raman modulation", "Vx", "Vy", "Vz", "Raman FRE","Raman AMP","Raman amplitude","raman_repump FRE","raman_repump AOM(amp)",
                                    "Push for OP fre","Optical Pumping fre","Optical Pumping amp","Push for OP amp",
                                    "RB1 fre","RB1 amp","RB2 fre","RB2 amp","RB3 fre","RB3 amp","RB1 FSK carrier","RB1 FSK hop"]:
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
            self.parent.editor_list_rois.setFixedWidth(400)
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
            self.parent.layout.addWidget(self.editor_label, self.indexloop+1, 8)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.editor_label]            
           
            # 代码编辑框（仅保留高亮，移除行号）
            self.editor_list = QtWidgets.QTextEdit(self)
            self.editor_list.setToolTip("请输入生成列表的Python代码，结果需存入list_to_get变量")
            self.editor_list.setFixedWidth(300)
            self.editor_list.setFixedHeight(200)
            # 等宽字体优化代码可读性
            self.editor_list.setStyleSheet("font-family: monospace; border: 1px solid #ccc;")
            self.parent.layout.addWidget(self.editor_list, self.indexloop+1, 9)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.editor_list]
            
            # 默认代码示例
            self.editor_list.setText("""import numpy as np
# create the list of values and set to list_to_get
list_to_get = np.sin(np.linspace(0, 2*np.pi, 20)).tolist()  # example--sin function""")
            
            # -------------------------- 简洁版Python语法高亮 --------------------------
            import re
            # 局部临时高亮类（仅在当前分支内生效，不污染全局）
            class _PyHighlighter(QtGui.QSyntaxHighlighter):
                def __init__(self, parent):
                    super().__init__(parent)
                    # 1. 定义高亮样式（关键字、字符串、注释、函数）
                    self.styles = {
                        'keyword': QtGui.QTextCharFormat(),
                        'string': QtGui.QTextCharFormat(),
                        'comment': QtGui.QTextCharFormat(),
                        'function': QtGui.QTextCharFormat()
                    }
                    # 关键字：蓝色粗体
                    self.styles['keyword'].setForeground(QtGui.QColor("#0000FF"))
                    self.styles['keyword'].setFontWeight(QtGui.QFont.Bold)
                    # 字符串：绿色
                    self.styles['string'].setForeground(QtGui.QColor("#008000"))
                    # 注释：灰色斜体
                    self.styles['comment'].setForeground(QtGui.QColor("#808080"))
                    self.styles['comment'].setFontItalic(True)
                    # 函数：橙色粗体
                    self.styles['function'].setForeground(QtGui.QColor("#C25600"))
                    self.styles['function'].setFontWeight(QtGui.QFont.Bold)
                    
                    # 2. 定义高亮规则（正则+样式对应）
                    self.rules = [
                        (r'\b(False|None|True|and|as|assert|async|await|break|class|continue|def|del|elif|else|except|finally|for|from|global|if|import|in|is|lambda|nonlocal|not|or|pass|raise|return|try|while|with|yield)\b', 'keyword'),
                        (r'"[^"]*"|'r"'[^']*'", 'string'),  # 匹配双引号/单引号字符串
                        (r'#.*$', 'comment'),              # 匹配单行注释
                        (r'\b[a-zA-Z_][a-zA-Z0-9_]*\s*\(', 'function')  # 匹配函数名
                    ]
                    # 编译正则（提升匹配效率）
                    self.compiled_rules = [(re.compile(pat), self.styles[sty]) for pat, sty in self.rules]
                
                # 核心高亮方法（重写父类）
                def highlightBlock(self, text):
                    for pat, fmt in self.compiled_rules:
                        for match in pat.finditer(text):
                            self.setFormat(match.start(), match.end()-match.start(), fmt)
            
            # 初始化高亮器（绑定到编辑框文档）
            self.highlighter = _PyHighlighter(self.editor_list.document())
            
            # -------------------------- 原有功能保持不变 --------------------------
            # 运行按钮
            self.show_button = QtWidgets.QPushButton("Show")
            self.show_button.setToolTip("运行代码生成列表")
            self.show_button.clicked.connect(self.run_code)
            self.parent.layout.addWidget(self.show_button, self.indexloop+1, 10)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.show_button]
            
            # 绘图区域
            self.figure = Figure(figsize=(5, 3), dpi=100)
            self.figure.set_tight_layout(True)
            self.canvas = FigureCanvas(self.figure)
            self.canvas.setParent(self.parent)
            self.canvas.setFixedWidth(400)
            self.canvas.setFixedHeight(200)
            self.parent.layout.addWidget(self.canvas, self.indexloop+1, 11, 1, 2)
            self.parent.list_widgets_per_SL[self.indexloop] += [self.canvas]
            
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


# # 初始化绘图相关组件的代码（通常在类的__init__方法中）
# def init_plotting(self):
#     # 创建matplotlib图形和画布
#     self.figure = plt.figure(facecolor='white', frameon=True)
#     self.canvas = FigureCanvas(self.figure)
    
#     # 创建布局并添加画布
#     self.plot_layout = pg.LayoutWidget()
#     self.plot_layout.addWidget(self.canvas, row=0, col=0)
    
#     # 将绘图布局添加到主界面（假设主布局为self.main_layout）
#     self.main_layout.addWidget(self.plot_layout, row=2, col=0)
    
    def oninitialization_scale(self):
        local_scale = 1  # linear
        local_scale_text = "linear scale"
        local_key_parameter = self.parent.paramSL[self.indexloop][0]
        
        if local_key_parameter in ["Duration Step", "State DO", "Value AO", "Blue Frequency", 
                                 "Delay Generator", "MW Generator 1", "MW Generator 2", "Dummy",
                                 "Freq AWG", "Red Frequency", "MW Carrier", "Raman frequency",
                                 "Raman modulation", "Vx", "Vy", "Vz", "Raman FRE","Raman AMP","Raman amplitude","raman_repump FRE","raman_repump AOM(amp)",
                                 "Push for OP fre","Optical Pumping fre","Optical Pumping amp","Push for OP amp",
                                 "RB1 fre","RB1 amp","RB2 fre","RB2 amp","RB3 fre","RB3 amp","RB1 FSK carrier","RB1 FSK hop"]:
            self.comboScale.setCurrentIndex(local_scale)
            self.onActivatedScale(local_scale_text)
            
    #功能添加，取消硬编码仪器位置
    def get_instru_index_by_name(self, target_instru_name):
        """
        根据仪器名称，查找paramInstru中对应的索引
        :param target_instru_name: 目标仪器名称（如"Blue Frequency"、"Raman"）
        :return: 找到的索引（int）；未找到返回-1（无异常抛出，便于后续判断）
        """
        try:
            # 1. 获取paramInstru列表（从层级结构中安全获取，避免属性不存在报错）
            add_instru_window = self.parent.parent.addInstrumentsWindow
            param_instru = getattr(add_instru_window, "paramInstru", [])
            
            # 2. 遍历列表，匹配仪器名称（忽略大小写，提高兼容性；处理单/双参数格式）
            for idx, instru_info in enumerate(param_instru):
                # instru_info[0] 是仪器名称（如["Blue Frequency", 11.0]中的第0项）
                if isinstance(instru_info, list) and len(instru_info) > 0:
                    current_name = str(instru_info[0]).strip()  # 去空格，避免格式差异
                    if current_name.lower() == target_instru_name.lower():
                        return idx  # 找到匹配，返回索引
            
            # 3. 未找到匹配的仪器名称
            print(f"未找到仪器：{target_instru_name}（paramInstru共{len(param_instru)}项）")
            return -1
    
        except Exception as e:
            # 捕获层级调用、属性不存在等异常，确保代码稳定不崩溃
            print(f"查找仪器索引失败：{str(e)}")
            return -1    
        
    def oninitialization_values(self):
        local_direction = 1  # left
        local_direction_text = "from left"
        local_key_parameter = self.parent.paramSL[self.indexloop][0]
        local_stepsize = 1
        local_nbstep = 1000
        local_initialstep = 0
        
        if local_key_parameter ==  "Duration Step":
            self.comboDirection.setCurrentIndex(local_direction)
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            

        elif local_key_parameter ==  "State DO":
            self.comboDirection.setCurrentIndex(local_direction)
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Value AO":
            self.comboDirection.setCurrentIndex(local_direction)
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Blue Frequency":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
            
        elif local_key_parameter ==  "Delay Generator":
            self.comboDirection.setCurrentIndex(local_direction)
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "MW Generator 1":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "MW Generator 2":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Dummy": 
            self.comboDirection.setCurrentIndex(local_direction)
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Freq AWG":
            self.comboDirection.setCurrentIndex(local_direction)
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Red Frequency":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "MW Carrier":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Raman frequency":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Raman amplitude":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
        
        elif local_key_parameter ==  "Raman":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Raman FRE":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Raman modulation":
            self.comboDirection.setCurrentIndex(local_direction)
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Vx":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Vy":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Vz":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Push for OP fre":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Optical Pumping amp":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
        elif local_key_parameter ==  "Optical Pumping fre":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "Push for OP amp":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "RB1 fre":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "raman_repump FRE":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "RB1 amp":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "raman_repump AOM(amp)":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
        elif local_key_parameter ==  "RB1 FSK carrier":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)  
        elif local_key_parameter ==  "RB1 FSK hop":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text) 
            
        elif local_key_parameter ==  "RB2 fre":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "RB2 amp":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
        
        elif local_key_parameter ==  "RB3 fre":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
            
        elif local_key_parameter ==  "RB3 amp":
            self.comboDirection.setCurrentIndex(local_direction)
            instru_index = self.get_instru_index_by_name(local_key_parameter)
            self.leStartValue.setText(str(self.parent.parent.addInstrumentsWindow.paramInstru[instru_index][1]))
            self.leStepValue.setText(str(local_stepsize))
            self.leNbStep.setText(str(local_nbstep))
            self.leInitialStep.setText(str(local_initialstep))
            self.onActivatedDirection(local_direction_text)
     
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
        message = ''
        for values in list_of_values[:-1]:
            message += values + '\n'
        message += list_of_values[-1]
            
        self.editor_list.setText(message)
        
    def write_code_in_box(self, code_in_box):
        message = code_in_box
        self.editor_list.setText(message)

        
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
            if int(text) <= 0: 
                text = str(1)
            self.parent.paramSL[self.indexloop][7]=int(text)
            self.leNbStep.setText(text)        
            initial_step = self.parent.paramSL[self.indexloop][8]
            if initial_step >= int(text):
                self.whichInitialStep(str(int(text)-1))

    def whichInitialStep(self,text):
        if text:
            nb_steps = self.parent.paramSL[self.indexloop][7]
            if int(text) >= nb_steps: 
                text = str(nb_steps-1)
            self.parent.paramSL[self.indexloop][8]=int(text)
            self.leInitialStep.setText(text)

    def clean_layout_SL(self):
        for widget in reversed(self.parent.list_widgets_per_SL[self.indexloop][3:]):
            self.parent.layout.removeWidget(widget)
            widget.hide()
        
        self.parent.list_widgets_per_SL[self.indexloop] = self.parent.list_widgets_per_SL[self.indexloop][:3]

    def clean_layout_from_scale(self):
        if self.key_parameter == "Duration Step":
            self.widget_to_remove_index = 6
        if self.key_parameter in ["MW Generator 1", "MW Generator 2", "Dummy", "Freq AWG", 
                                "MW Carrier", "Raman frequency", "Raman modulation", "Vx", 
                                "Vy", "Vz", "Raman FRE","Raman AMP","Raman amplitude"]:
            self.widget_to_remove_index = 4
        if self.key_parameter in ["Blue Frequency", "Red Frequency",
                                  "Push for OP fre","Optical Pumping fre","Optical Pumping amp","Push for OP amp","raman_repump FRE","raman_repump AOM(amp)",
                                  "RB1 fre","RB1 amp","RB2 fre","RB2 amp","RB3 fre","RB3 amp","RB1 FSK carrier","RB1 FSK hop"]:
            self.widget_to_remove_index = 5
        if self.key_parameter in ["Value AO", "Delay Generator"]:
            self.widget_to_remove_index = 8
            
        for widget in reversed(self.parent.list_widgets_per_SL[self.indexloop][self.widget_to_remove_index:]):
            self.parent.layout.removeWidget(widget)
            widget.hide()
            
        self.parent.list_widgets_per_SL[self.indexloop] = self.parent.list_widgets_per_SL[self.indexloop][:self.widget_to_remove_index]