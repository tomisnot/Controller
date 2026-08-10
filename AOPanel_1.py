# -*- coding: utf-8 -*-
"""
AO控制器：Excel表格风格 + 批量修改 + 与DO对齐 + 行高拉伸
核心：1. 保持列数=nbSteps+2（避免数据结构变化）；2. 最后一列宽度=DO后两列和；3. 行高自适应拉伸
"""
from PyQt5 import QtGui, QtCore
from PyQt5 import QtWidgets, QtCore
import sys
import numpy as np


#function use for min decimal
def format_float_to_min_precision(value, max_decimals=6):
    if isinstance(value, float) and value.is_integer():
        return f"{value:.1f}"
    
    formatted = f"{value:.{max_decimals}f}"
    if '.' in formatted:
        formatted = formatted.rstrip('0').rstrip('.') if '.' in formatted else formatted
    return formatted if formatted else "0"  
    
# ===================== 统一委托：完全保留 =====================
class AODelegate(QtWidgets.QStyledItemDelegate):
    def createEditor(self, parent, option, index):
        cell_type = index.data(QtCore.Qt.UserRole)
        if cell_type == "value":
            editor = QtWidgets.QLineEdit(parent)
            #输入的电压的精度和范围设置
            validator = QtGui.QDoubleValidator(-10.0, 10.0, 6, editor)
            editor.setValidator(validator)
            editor.setAlignment(QtCore.Qt.AlignCenter)
            return editor
        elif cell_type == "action_name":
            editor = QtWidgets.QLineEdit(parent)
            editor.setAlignment(QtCore.Qt.AlignCenter)
            return editor
        else:
            return None

    
    def setEditorData(self, editor, index):
        val = index.data(QtCore.Qt.EditRole) or ""
        if isinstance(val, (int, float)):
            editor.setText(format_float_to_min_precision(val))
        else:
            editor.setText(str(val))

    def setModelData(self, editor, model, index):
        text = editor.text().strip()
        cell_type = index.data(QtCore.Qt.UserRole)
        if cell_type == "value":
            try:
                val = float(text) if text else 0.0
            except ValueError:
                val = 0.0
            model.setData(index, val, QtCore.Qt.EditRole)
        elif cell_type == "action_name":
            model.setData(index, text, QtCore.Qt.EditRole)


# ===================== AO控制器主面板（行高拉伸 + 列宽对齐） =====================
class PanelAO (QtWidgets.QWidget):
    def __init__(self, parent, labelActionAOChart, timeInstructionAO, nbChannelsAO, nbSteps):
        QtWidgets.QWidget.__init__(self, parent)
        self.parent = parent
        self.labelActionAOChart = labelActionAOChart
        self.timeInstructionAO = timeInstructionAO
        self.nbChannelsAO = nbChannelsAO
        self.nbSteps = nbSteps
        
        # 批量选择状态（保留）
        self.is_dragging = False
        self.drag_start_pos = None
        
        self.init_ui()
        
    def init_ui(self):
        """初始化：列宽对齐DO + 行高拉伸"""
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        
        # 1. 表格列数保持nbSteps+2（不新增列，避免数据结构变化）
        self.table = QtWidgets.QTableWidget()
        self.table.setRowCount(self.nbChannelsAO + 1)
        self.table.setColumnCount(self.nbSteps + 2)  # 关键：保持原有列数
        
        # 尺寸策略（增强：水平+垂直都占满父容器）
        self.table.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding,
            QtWidgets.QSizePolicy.Expanding
        )
        
        # 表格样式（与DO统一）
        self.table.setStyleSheet("""
            QTableWidget {
                border: 1px solid #cccccc;
                gridline-color: #cccccc;
                background-color: white;
            }
            QTableWidget::item {
                border: 0px solid #eeeeee;
            }
            QTableWidget::item:selected {
                background-color: #4a86e8;
                color: white;
            }
        """)
        
        # 批量选择配置（保留）
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectItems)
        self.table.setEditTriggers(
            QtWidgets.QAbstractItemView.DoubleClicked |
            QtWidgets.QAbstractItemView.SelectedClicked
        )
        self.table.horizontalHeader().hide()
        self.table.verticalHeader().hide()
        
        # ========== 核心新增：行高拉伸配置 ==========
        # 垂直表头设为Stretch：所有行自动均分表格高度
        self.table.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        # 设置所有行的最小高度（避免拉伸过窄，与DO保持一致）
        self.table.verticalHeader().setMinimumSectionSize(20)
        
        # ========== 列模式配置（保留：与DO对齐） ==========
        # 列0（动作列）：固定宽度
        self.table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Fixed)
        # 列1~nbSteps（步骤列）：自动拉伸
        for col in range(1, self.nbSteps + 1):
            self.table.horizontalHeader().setSectionResizeMode(col, QtWidgets.QHeaderView.Stretch)
        # 列nbSteps+1（最后一列）：固定宽度（=DO的Channel+Invert列宽度和）
        self.table.horizontalHeader().setSectionResizeMode(self.nbSteps + 1, QtWidgets.QHeaderView.Fixed)
        
        # 最小列宽（保留）
        self.table.horizontalHeader().setMinimumSectionSize(35)
        
        # 委托+填充+绑定（保留）
        self.delegate = AODelegate()
        self.table.setItemDelegate(self.delegate)
        self.fill_table()
        self.bind_signals()
        
        main_layout.addWidget(self.table, stretch=1)  # 新增：表格垂直拉伸
        self.setLayout(main_layout)
        
        # AO面板尺寸策略（保留）
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding,
            QtWidgets.QSizePolicy.Expanding
        )
        

      
    def fill_table(self):
        """填充数据：移除固定行高，保留列宽对齐逻辑"""
        # 标题行：跨列范围匹配原有列数
        title_item = self._create_static_item("Analog Outputs Controller (in V)")
        self.table.setItem(0, 0, title_item)
        self.table.setSpan(0, 0, 1, self.nbSteps + 2)
        
        # ========== 核心修改：删除固定行高的硬编码 ==========
        # （移除了原代码中setRowHeight的所有设置）
        
        # 填充电压值单元格（保留原有逻辑）
        for i in range(self.nbChannelsAO):
            for j in range(self.nbSteps):
                row = i + 1
                col = j + 1
                val = self.timeInstructionAO[i][j]
                item = QtWidgets.QTableWidgetItem(format_float_to_min_precision(val))
                item.setTextAlignment(QtCore.Qt.AlignCenter)
                item.setData(QtCore.Qt.UserRole, "value")
                item.setData(QtCore.Qt.UserRole + 1, (i, j))
                item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsEditable | QtCore.Qt.ItemIsSelectable)
                self.table.setItem(row, col, item)
        
        # 填充动作名称单元格（保留）
        for i in range(self.nbChannelsAO):
            row = i + 1
            col = 0
            val = self.labelActionAOChart[0][i]
            item = QtWidgets.QTableWidgetItem(str(val))
            item.setTextAlignment(QtCore.Qt.AlignCenter)
            item.setData(QtCore.Qt.UserRole, "action_name")
            item.setData(QtCore.Qt.UserRole + 1, i)
            item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsEditable | QtCore.Qt.ItemIsSelectable)
            self.table.setItem(row, col, item)
        
        # 填充通道名称（最后一列）
        for i in range(self.nbChannelsAO):
            row = i + 1
            col = self.nbSteps + 1
            text = f"AO{i}"
            item = self._create_static_item(text)
            self.table.setItem(row, col, item)
        
        # ========== 列宽配置（保留：与DO对齐） ==========
        # 动作列（列0）：自定义宽度（与DO的Action列一致）
        self.table.setColumnWidth(0, 100)
        
        # 最后一列（nbSteps+1）：宽度=DO的Channel列+Invert列宽度和
        do_channel_width = 60    # DO的Channel列宽度
        do_invert_width = 40     # DO的Invert列宽度
        self.table.setColumnWidth(self.nbSteps + 1, do_channel_width + do_invert_width)
    
    def bind_signals(self):
        """绑定信号（完全保留）"""
        self.table.itemChanged.connect(self.on_item_changed)
        self.table.mousePressEvent = self.on_mouse_press
        self.table.mouseMoveEvent = self.on_mouse_move
        self.table.mouseReleaseEvent = self.on_mouse_release
        self.table.keyPressEvent = self.on_key_press
        self.table.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.on_right_click_menu)
    
    # ---------------------- 批量选择逻辑（完全保留） ----------------------
    def on_mouse_press(self, event):
        pos = event.pos()
        item = self.table.itemAt(pos)
        if item and item.data(QtCore.Qt.UserRole) == "value":
            self.is_dragging = True
            self.drag_start_pos = pos
            if not (event.modifiers() & (QtCore.Qt.ControlModifier | QtCore.Qt.ShiftModifier)):
                self.table.clearSelection()
        QtWidgets.QTableWidget.mousePressEvent(self.table, event)
    
    def on_mouse_move(self, event):
        if self.is_dragging and self.drag_start_pos:
            start_index = self.table.indexAt(self.drag_start_pos)
            current_index = self.table.indexAt(event.pos())
            if start_index.isValid() and current_index.isValid():
                min_row = min(start_index.row(), current_index.row())
                max_row = max(start_index.row(), current_index.row())
                min_col = min(start_index.column(), current_index.column())
                max_col = max(start_index.column(), current_index.column())
                min_col = max(min_col, 1)
                max_col = min(max_col, self.nbSteps)
                min_row = max(min_row, 1)
                max_row = min(max_row, self.nbChannelsAO)
                selection_range = QtWidgets.QTableWidgetSelectionRange(
                    min_row, min_col, max_row, max_col
                )
                self.table.setRangeSelected(selection_range, True)
        QtWidgets.QTableWidget.mouseMoveEvent(self.table, event)
    
    def on_mouse_release(self, event):
        self.is_dragging = False
        self.drag_start_pos = None
        QtWidgets.QTableWidget.mouseReleaseEvent(self.table, event)
    
    # ---------------------- 批量修改逻辑（完全保留） ----------------------
    def on_item_changed(self, item):
        if not item:
            return
        cell_type = item.data(QtCore.Qt.UserRole)
        if cell_type != "value":
            self.sync_action_name(item)
            return
        new_value = item.text().strip()
        try:
            float_val = float(new_value) if new_value else 0.0
        except ValueError:
            float_val = 0.0
        selected_value_items = [
            i for i in self.table.selectedItems()
            if i.data(QtCore.Qt.UserRole) == "value" and i != item
        ]
        if not selected_value_items:
            self.sync_value_to_array(item, float_val)
            return
        self.table.blockSignals(True)
        try:
            for selected_item in selected_value_items:
                selected_item.setText(format_float_to_min_precision(float_val))
                self.sync_value_to_array(selected_item, float_val)
            self.sync_value_to_array(item, float_val)
        finally:
            self.table.blockSignals(False)
        self.table.viewport().update()

    #todo:将decimals从3改为5
    def on_key_press(self, event):
        selected_value_items = [
            i for i in self.table.selectedItems()
            if i.data(QtCore.Qt.UserRole) == "value"
        ]
        if not selected_value_items:
            QtWidgets.QTableWidget.keyPressEvent(self.table, event)
            return
        if event.key() == QtCore.Qt.Key_Space:
            input_val, ok = QtWidgets.QInputDialog.getDouble(
                self, "批量赋值", "请输入电压值（V）：",
                value=0.0, min=-10.0, max=10.0, decimals=5
            )
            if ok:
                self.table.blockSignals(True)
                try:
                    for item in selected_value_items:
                        item.setText(format_float_to_min_precision(input_val))
                        self.sync_value_to_array(item, input_val)
                finally:
                    self.table.blockSignals(False)
                self.table.viewport().update()
            event.accept()
            return
        QtWidgets.QTableWidget.keyPressEvent(self.table, event)
    
    def on_right_click_menu(self, pos):
        item = self.table.itemAt(pos)
        if not item or item.data(QtCore.Qt.UserRole) != "value":
            return
        selected_value_items = [
            i for i in self.table.selectedItems()
            if i.data(QtCore.Qt.UserRole) == "value"
        ]
        if not selected_value_items:
            return
        menu = QtWidgets.QMenu(self.table)
        batch_action = menu.addAction("批量赋值")
        action = menu.exec_(self.table.mapToGlobal(pos))
        if action == batch_action:
            input_val, ok = QtWidgets.QInputDialog.getDouble(
                self, "批量赋值", "请输入电压值（V）：",
                value=0.0, min=-10.0, max=10.0, decimals=5
            )
            if ok:
                self.table.blockSignals(True)
                try:
                    for item in selected_value_items:
                        item.setText(format_float_to_min_precision(input_val))
                        self.sync_value_to_array(item, input_val)
                finally:
                    self.table.blockSignals(False)
                self.table.viewport().update()
    
    # ---------------------- 数据同步逻辑（完全保留） ----------------------
    def sync_value_to_array(self, item, float_val):
        index_data = item.data(QtCore.Qt.UserRole + 1)
        if isinstance(index_data, tuple) and len(index_data) == 2:
            i, j = index_data
            self.timeInstructionAO[i][j] = float_val
    
    def sync_action_name(self, item):
        cell_type = item.data(QtCore.Qt.UserRole)
        index_data = item.data(QtCore.Qt.UserRole + 1)
        new_value = item.text().strip()
        if cell_type == "action_name" and isinstance(index_data, int):
            i = index_data
            self.labelActionAOChart[0][i] = new_value
    
    def _create_static_item(self, text):
        item = QtWidgets.QTableWidgetItem(text)
        item.setTextAlignment(QtCore.Qt.AlignCenter)
        item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
        return item


# ===================== 测试入口（保留） =====================
if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    
    nbChannelsAO = 3
    nbSteps = 6  # 匹配截图Nb Steps=6
    labelActionAOChart = np.asarray([["Action0", "Action1", "Action2"]], dtype=np.str_)
    timeInstructionAO = np.array([
        [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
        [0.5, 1.5, 2.5, 3.5, 4.5, 5.5],
        [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
    ], dtype=float)
    
    window = PanelAO(
        None, 
        labelActionAOChart=labelActionAOChart,
        timeInstructionAO=timeInstructionAO,
        nbChannelsAO=nbChannelsAO,
        nbSteps=nbSteps
    )
    window.resize(1200, 500)
    window.setWindowTitle("AO Panel - 行高拉伸 + 列宽对齐DO")
    window.show()
    
    sys.exit(app.exec_())