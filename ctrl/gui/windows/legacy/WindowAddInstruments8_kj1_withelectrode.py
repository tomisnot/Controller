# -*- coding: utf-8 -*-
"""
Created on  20250827

@author: CHADOQ
"""

from PyQt5 import QtWidgets, QtCore

# R31 G2: 继承 BaseWindow
from ctrl.gui.base import BaseWindow


class AddInstrumentsWindow(BaseWindow):
    """
    仪器参数配置窗口，允许用户添加/删除仪器并设置其参数
    每个仪器类型都有对应的单位设置，Raman仪器将有两个参数输入框a
    """

    # 发送仪器参数设置完成的信号
    setInstruParamSignal = QtCore.pyqtSignal()

    def __init__(self, parent, tab):
        QtWidgets.QWidget.__init__(self)
        super().__init__(parent=parent, tab=tab)  # R31 G2
        self.parent = parent
        self.indexRemoveInstrument = 0
        self.tab = tab
        self.creationInterface()
    
    
    def creationInterface(self):
        self.setWindowTitle("Add Instruments")
        self.layout = QtWidgets.QGridLayout()
        
        # 添加仪器按钮
        self.addOneInstrumentButton = QtWidgets.QPushButton("Add one Instrument", self)
        self.addOneInstrumentButton.clicked.connect(self.addOneInstrument)
        self.layout.addWidget(self.addOneInstrumentButton, 0, 0)
        
        # 删除仪器相关控件
        self.removeInstrumentLabel = QtWidgets.QLabel(self)
        self.removeInstrumentLabel.setText("Remove Instrument n°")
        self.layout.addWidget(self.removeInstrumentLabel, 0, 9)
        
        self.removeInstrumentLE = QtWidgets.QLineEdit(self)
        self.removeInstrumentLE.textChanged[str].connect(self.whichRemoveInstrument)
        self.layout.addWidget(self.removeInstrumentLE, 0, 10)
        
        self.removeInstrumentButton = QtWidgets.QPushButton("Remove", self)
        self.removeInstrumentButton.clicked.connect(self.removeInstrument)
        self.layout.addWidget(self.removeInstrumentButton, 0, 11)
        
        # 确认按钮
        self.setInstruParamButton = QtWidgets.QPushButton("OK", self)
        self.setInstruParamButton.clicked.connect(self.setInstruParam)
        self.layout.addWidget(self.setInstruParamButton, 0, 12)
        
        # 仪器参数存储列表
        self.paramInstru = []
        # 存储每个仪器对应的GUI组件
        self.list_widgets_per_instru = []
        # 仪器总数
        self.nbInstru = 0
                    
        self.tab.setLayout(self.layout)
        
    def addOneInstrument(self):
        """添加一个新仪器到界面"""
        self.nbInstru += 1  
        self.paramInstru += [[0]]  # 初始化新仪器的参数列表

        # 仪器标签
        self.labelInstru = QtWidgets.QLabel(self)
        self.labelInstru.setText(f"Instrument {self.nbInstru}")
        self.layout.addWidget(self.labelInstru, self.nbInstru, 0)
        
        # 创建仪器选择下拉框
        self.comboInstru = ComboInstru(parent=self, indexInstru=self.nbInstru-1)
        self.layout.addWidget(self.comboInstru, self.nbInstru, 1)

        self.list_widgets_per_instru.append([self.labelInstru, self.comboInstru])
        
    def whichRemoveInstrument(self, text):
        if text:
            self.indexRemoveInstrument = int(text) - 1   
            
    def removeInstrument(self, index=None):
        if type(index) != int: 
            index = self.indexRemoveInstrument

        if 0 <= index < self.nbInstru:  # 增加索引有效性检查
            self.nbInstru -= 1
            self.paramInstru.pop(index)
            self.paramInstru_memory = self.paramInstru
            
            # 更新剩余仪器的索引
            for i in range(self.nbInstru):
                if i >= index: 
                    self.activateComboInstru(i)
            
            # 清除最后一个仪器的界面元素
            if self.list_widgets_per_instru and self.nbInstru < len(self.list_widgets_per_instru):
                self.list_widgets_per_instru[self.nbInstru][1].clean_layout_instru()
                for widget in reversed(self.list_widgets_per_instru[-1]):
                    self.layout.removeWidget(widget)
                    widget.hide()
                self.list_widgets_per_instru = self.list_widgets_per_instru[:self.nbInstru]
        
    def setInstruParam(self):
        self.setInstruParamSignal.emit()
        
    def create_instru_window(self):
        '''从保存的配置创建仪器界面'''
        # 移除之前的仪器
        N = self.nbInstru
        for i in range(N-1, -1, -1):
            self.removeInstrument(index=i)
        
        # 从父窗口获取仪器参数
        self.paramInstru_memory = self.parent.paramInstru
        self.nbInstru_memory = len(self.paramInstru_memory)
        
        self.nbInstru = 0
        # 逐个创建仪器
        for i in range(self.nbInstru_memory):
            self.addOneInstrument()
            self.activateComboInstru(i)
            
    def activateComboInstru(self, index_instru):
        if (0 <= index_instru < len(self.list_widgets_per_instru) and 
            0 <= index_instru < len(self.paramInstru_memory)):
            widgets_to_activate = self.list_widgets_per_instru[index_instru][1]
            memory = self.paramInstru_memory[index_instru]
            # print("aaaaaa")
            widgets_to_activate.on_activated_comboInstru(memory[0])
            
            # 设置参数值（处理单参数和双参数情况，兼容字符串形式的列表）
            if len(memory) > 1 and memory[1] is not None:
                # 对于Raman仪器的双参数（字符串形式如"[10,5]"）
                if memory[0] == "Raman":
                    try:
                        # 1. 移除字符串中的空格（处理"[10, 5]"等带空格的情况）
                        param_str = str(memory[1]).replace(" ", "")
                        # 2. 去除首尾的方括号，按逗号分割为两个元素
                        if param_str.startswith("[") and param_str.endswith("]"):
                            param_list = param_str[1:-1].split(",")
                            # 3. 验证是否至少有两个参数
                            if len(param_list) >= 2:
                                # 4. 转换为数值并设置到输入框
                                widgets_to_activate.whichFreq(param_list[0])  # FRE值
                                widgets_to_activate.whichAmp(param_list[1])  # AMP值
                            else:
                                print(f"Raman参数不足2个: {param_str}")
                        else:
                            print(f"Raman参数格式错误（需带方括号）: {param_str}")
                    except Exception as e:
                        print(f"解析Raman参数失败: {e}")
                # 处理单参数仪器
                else:
                    widgets_to_activate.whichFreq(str(memory[1]))


class ComboInstru(QtWidgets.QComboBox):
    # 定义每个仪器对应的单位
    INSTRUMENT_UNITS = {
        "Choose": "",
        "Blue Frequency": "MHz",
        "MW Generator 1": "MHz",
        "MW Generator 2": "MHz",
        "AWG Generator": "MHz",
        "Red Frequency": "MHz",
        "MW Carrier": "MHz",
        "Raman frequency": "MHz",
        "Raman modulation": "Hz",
        "Vx": "mV",
        "Vy": "mV",
        "Vz": "mV",
        "V1offset(V001)": "mV",
        "V2offset(V011)": "mV",
        "V3offset(V000)": "mV",
        "V4offset(V010)": "mV",
        "V5offset(V100)": "mV",
        "V6offset(V110)": "mV",
        "V7offset(V101)": "mV",
        "V8offset(V111)": "mV",
        "Raman amplitude": "dBm",
        "840 trap AOM(amp)": "mV",
        "840 trap FRE": "MHz",
        "moving tweezer FRE": "MHz",
        "moving tweezer AOM(amp)": "mV",
        "coolmot AOM(amp)": "mV",
        "coolpush AOM(amp)": "mV",
        "coolpush FRE": "MHz",
        "coolmot FRE": "MHz",
        "repump FRE": "MHz",
        "raman_repump FRE": "MHz",
        "repump AOM(amp)": "mV",
        "raman_repump AOM(amp)": "mV",
        "Blue amplitude": "dBm",
        "Red amplitude": "dBm",
        "Push for OP fre": "MHz",
        "Push for OP amp": "mV",
        "Optical Pumping fre": "MHz",
        "Optical Pumping amp": "mV",
        "RB1 fre": "MHz",
        "RB1 amp": "mV",
        "RB2 fre": "MHz",
        "RB2 amp": "mV",
        "RB3 fre": "MHz",
        "RB3 amp": "mV",
        "RB1 FSK carrier": "MHz",
        "RB1 FSK hop": "MHz",
        "Addressing fre": "MHz",
        "Addressing amp": "mV",
        "Rydberg Blue AOM fre": "MHz",
        "Rydberg Blue AOM amp": "mV",
        "Rydberg Red AOM fre": "MHz",
        "Rydberg Red AOM amp": "mV",
        "Addressing offset_x": "um",
        "Addressing offset_y": "um",
        "freezing pulse freq":"MHz",
        "freezing pulse amp":"(0-63)",
        "Raman": {"FRE": "MHz", "AMP": "dBm"}  # Raman特殊处理，包含两个参数
    }
    
    def __init__(self, parent, indexInstru):
        QtWidgets.QComboBox.__init__(self, parent)
        self.parent = parent
        self.indexInstru = indexInstru
        self.delayGeneratorWindow = None
        
        # 添加所有仪器选项
        for instrument in self.INSTRUMENT_UNITS.keys():
            self.addItem(instrument)
            
        self.activated[str].connect(self.on_activated_comboInstru)
        
    def on_activated_comboInstru(self, text):
        self.clean_layout_instru()            
        
        # 处理Raman仪器的特殊情况（双参数）
        if text == "Raman":
            # Raman参数存储格式：[仪器名称, [FRE值, AMP值], {参数:单位}]
            self.parent.paramInstru[self.indexInstru] = [
                text, 
                [None, None],  # 初始化两个参数值
            ]
            
            # 添加FRE参数标签和输入框
            self.labelFreq = QtWidgets.QLabel(self)
            self.labelFreq.setText(f"FRE ({self.INSTRUMENT_UNITS[text]['FRE']})")
            self.parent.layout.addWidget(self.labelFreq, self.indexInstru + 1, 3)   
            self.parent.list_widgets_per_instru[self.indexInstru].append(self.labelFreq)
            
            self.leFreq = QtWidgets.QLineEdit(self)
            self.leFreq.textChanged[str].connect(self.whichFreq)
            self.parent.layout.addWidget(self.leFreq, self.indexInstru + 1, 4)
            self.parent.list_widgets_per_instru[self.indexInstru].append(self.leFreq)
            
            # 添加AMP参数标签和输入框
            self.labelAmp = QtWidgets.QLabel(self)
            self.labelAmp.setText(f"AMP ({self.INSTRUMENT_UNITS[text]['AMP']})")
            self.parent.layout.addWidget(self.labelAmp, self.indexInstru + 1, 5)   
            self.parent.list_widgets_per_instru[self.indexInstru].append(self.labelAmp)
            
            self.leAmp = QtWidgets.QLineEdit(self)
            self.leAmp.textChanged[str].connect(self.whichAmp)
            self.parent.layout.addWidget(self.leAmp, self.indexInstru + 1, 6)
            self.parent.list_widgets_per_instru[self.indexInstru].append(self.leAmp)
            
        # 处理普通仪器（单参数）
        elif text != "Choose":
            unit = self.INSTRUMENT_UNITS.get(text, "MHz")
            
            # 普通仪器参数存储格式：[仪器名称, 参数值, 单位]
            self.parent.paramInstru[self.indexInstru] = [text, None]
            
            # 设置标签文本
            label_prefix = "Frequency" if unit in ["MHz", "Hz"] else "Value"
            self.labelFreq = QtWidgets.QLabel(self)
            self.labelFreq.setText(f"{label_prefix} ({unit})")
            self.parent.layout.addWidget(self.labelFreq, self.indexInstru + 1, 3)   
            self.parent.list_widgets_per_instru[self.indexInstru].append(self.labelFreq)
            
            # 创建输入框
            self.leFreq = QtWidgets.QLineEdit(self)
            self.leFreq.textChanged[str].connect(self.whichFreq)
            self.parent.layout.addWidget(self.leFreq, self.indexInstru + 1, 4)
            self.parent.list_widgets_per_instru[self.indexInstru].append(self.leFreq)
        
        # 设置当前选中项
        self.setCurrentText(text)
    
    def whichFreq(self, text):
        """处理频率/FRE参数的输入"""
        if text:
            try:
                value = float(text)
                # 区分Raman和普通仪器的参数存储方式
                if self.currentText() == "Raman":
                    # Raman的第一个参数(FRE)
                    if len(self.parent.paramInstru[self.indexInstru][1]) >= 1:
                        self.parent.paramInstru[self.indexInstru][1][0] = value
                    else:
                        self.parent.paramInstru[self.indexInstru][1].append(value)
                else:
                    # 普通仪器的参数
                    self.parent.paramInstru[self.indexInstru][1] = value
                self.leFreq.setText(text)
            except ValueError:
                pass

    def whichAmp(self, text):
        """处理Raman仪器的AMP参数输入"""
        if text and self.currentText() == "Raman":
            try:
                value = float(text)
                # Raman的第二个参数(AMP)
                if len(self.parent.paramInstru[self.indexInstru][1]) >= 2:
                    self.parent.paramInstru[self.indexInstru][1][1] = value
                else:
                    # 确保列表有足够的长度
                    while len(self.parent.paramInstru[self.indexInstru][1]) < 1:
                        self.parent.paramInstru[self.indexInstru][1].append(None)
                    self.parent.paramInstru[self.indexInstru][1].append(value)
                self.leAmp.setText(text)
            except ValueError:
                pass

    def clean_layout_instru(self):
        """清除当前仪器的额外控件"""
        if len(self.parent.list_widgets_per_instru) > self.indexInstru:
            # 保留前两个控件（标签和下拉框），清除其他
            for widget in reversed(self.parent.list_widgets_per_instru[self.indexInstru][2:]):
                self.parent.layout.removeWidget(widget)
                widget.hide()
            
            self.parent.list_widgets_per_instru[self.indexInstru] = self.parent.list_widgets_per_instru[self.indexInstru][:2]
    