# -*- coding: utf-8 -*-
"""
最终版：支持拖动批量编辑 + 行高/列宽双拉伸（适配窗口大小）
核心调整：状态格未选中颜色改为白色 + 取消状态格间隔
"""

from PyQt5 import QtWidgets, QtCore, QtGui
import sys
import numpy as np

# 颜色定义（保留，仅状态格未选中时不用noCol）
noCol = [224,224,224] 
blue = [102,178,255]
orange = [255,178,102]
yellow = [255,255,102]
purple = [178,140,255]
green = [152,255,152]
red = [255,102,102]
colorChart = [red,orange,yellow,green,blue,purple]

# ===================== 统一委托：修改状态格绘制逻辑（仅改此处） =====================
class UnifiedDelegate(QtWidgets.QStyledItemDelegate):
    """统一委托，调整状态格颜色和间隔"""
    def paint(self, painter, option, index):
        # 判断是否为状态块
        state_data = index.data(QtCore.Qt.UserRole)
        line_idx_data = index.data(QtCore.Qt.UserRole + 1)
        
        if state_data is not None and line_idx_data is not None:
            # 安全读取数据（原逻辑保留）
            state = 0
            if isinstance(state_data, (int, np.integer)):
                state = int(state_data)
            elif state_data is not None:
                state = int(state_data) if str(state_data).isdigit() else 0
            
            line_idx = 0
            if isinstance(line_idx_data, (int, np.integer)):
                line_idx = int(line_idx_data)
            elif line_idx_data is not None:
                try:
                    line_idx = int(line_idx_data)
                except (ValueError, TypeError):
                    line_idx = 0
            
            # ========== 核心调整1：取消状态格间隔（去掉adjusted缩小） ==========
            rect = option.rect  # 直接用单元格完整区域，不缩小
            painter.save()
            painter.setRenderHint(QtGui.QPainter.Antialiasing)
            
            # ========== 核心调整2：状态格未选中颜色改为白色（与其他格子一致） ==========
            if not (option.state & QtWidgets.QStyle.State_Enabled):
                bg_color = QtGui.QColor(200, 200, 200)  # 禁用状态保留灰色
            elif state == 0:
                bg_color = QtGui.QColor(255, 255, 255)  # 未选中→白色（与其他格子一致）
            else:
                color_idx = line_idx % 6
                bg_color = QtGui.QColor(*colorChart[color_idx])  # 选中状态保留原颜色
            painter.fillRect(rect, bg_color)
            
            # 选中状态高亮（原逻辑保留）
            if option.state & QtWidgets.QStyle.State_Selected:
                painter.setPen(QtGui.QColor(0, 191, 255))
                painter.setBrush(QtCore.Qt.NoBrush)
                painter.drawRect(rect)
            # ========== 核心调整3：取消非选中状态的边框（避免间隔） ==========
            # else:
            #     painter.setPen(QtGui.QColor(200,200,200))
            #     painter.drawRect(rect)
            
            painter.restore()
        else:
            # 普通单元格默认绘制（原逻辑保留）
            super().paint(painter, option, index)

    # 以下createEditor/setEditorData/setModelData方法完全保留，不修改
    def createEditor(self, parent, option, index):
        state_data = index.data(QtCore.Qt.UserRole)
        line_idx_data = index.data(QtCore.Qt.UserRole + 1)
        if state_data is not None and line_idx_data is not None:
            return None
        data_info = index.data(QtCore.Qt.UserRole)
        if isinstance(data_info, tuple) and data_info[0] == "time":
            editor = QtWidgets.QLineEdit(parent)
            editor.setValidator(QtGui.QIntValidator())
            editor.setAlignment(QtCore.Qt.AlignCenter)
            return editor
        editor = QtWidgets.QLineEdit(parent)
        editor.setAlignment(QtCore.Qt.AlignCenter)
        return editor

    def setEditorData(self, editor, index):
        val = index.data(QtCore.Qt.EditRole) or ""
        editor.setText(str(val))

    def setModelData(self, editor, model, index):
        text = editor.text().strip()
        data_info = index.data(QtCore.Qt.UserRole)
        if isinstance(data_info, tuple) and data_info[0] == "time":
            try:
                val = int(text) if text else 0
                model.setData(index, val, QtCore.Qt.EditRole)
            except ValueError:
                model.setData(index, 0, QtCore.Qt.EditRole)
        else:
            model.setData(index, text, QtCore.Qt.EditRole)

# ===================== 主面板：完全保留原逻辑（无任何修改） =====================
class PanelDO(QtWidgets.QWidget):
    def __init__(self, parent, labelActionDOChart, labelStepDAOChart, 
                 timeInstructionDO, invertDOChart, nbChannelsDO, nbSteps):
        super().__init__(parent)
        self.labelActionDOChart = labelActionDOChart
        self.labelStepDAOChart = labelStepDAOChart
        self.timeInstructionDO = timeInstructionDO
        self.invertDOChart = invertDOChart
        self.nbChannelsDO = int(nbChannelsDO) if isinstance(nbChannelsDO, (int, float, np.integer)) else 0
        self.nbSteps = int(nbSteps) if isinstance(nbSteps, (int, float, np.integer)) else 0
        self.status_block_rows = list(range(4, 4 + self.nbChannelsDO))
        self.status_block_cols = list(range(1, 1 + self.nbSteps))
        self.is_dragging = False
        self.drag_start_pos = None
        self.drag_start_item = None
        self._validate_init_params()
        self.init_ui()

    def _validate_init_params(self):
        print("=== DO面板初始化参数校验 ===")
        print(f"nbChannelsDO: {self.nbChannelsDO} (类型: {type(self.nbChannelsDO)})")
        print(f"nbSteps: {self.nbSteps} (类型: {type(self.nbSteps)})")
        print(f"timeInstructionDO维度: {self.timeInstructionDO.shape if isinstance(self.timeInstructionDO, np.ndarray) else '非数组'}")
        print(f"状态块行范围: {self.status_block_rows}")
        print(f"状态块列范围: {self.status_block_cols}")
        print(f"invertDOChart维度: {self.invertDOChart.shape if isinstance(self.invertDOChart, np.ndarray) else '非数组'}")
        print("============================")

    def init_ui(self):
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        self.table = QtWidgets.QTableWidget()
        self.table.setRowCount(4 + self.nbChannelsDO)
        self.table.setColumnCount(1 + self.nbSteps + 2)
        self.table.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding,
            QtWidgets.QSizePolicy.Expanding
        )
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
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectItems)
        self.table.setEditTriggers(
            QtWidgets.QAbstractItemView.DoubleClicked |
            QtWidgets.QAbstractItemView.SelectedClicked |
            QtWidgets.QAbstractItemView.EditKeyPressed
        )
        self.table.horizontalHeader().hide()
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.table.verticalHeader().setMinimumSectionSize(20)
        self.table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Fixed)
        for col in range(1, self.nbSteps + 1):
            self.table.horizontalHeader().setSectionResizeMode(col, QtWidgets.QHeaderView.Stretch)
        if self.nbSteps + 1 < self.table.columnCount():
            self.table.horizontalHeader().setSectionResizeMode(self.nbSteps + 1, QtWidgets.QHeaderView.Fixed)
        if self.nbSteps + 2 < self.table.columnCount():
            self.table.horizontalHeader().setSectionResizeMode(self.nbSteps + 2, QtWidgets.QHeaderView.Fixed)
        self.table.horizontalHeader().setMinimumSectionSize(35)
        self.delegate = UnifiedDelegate()
        self.table.setItemDelegate(self.delegate)
        self.fill_table()
        self.bind_signals()
        main_layout.addWidget(self.table, stretch=1)
        self.table.setContentsMargins(0, 0, 0, 0)
        self.setLayout(main_layout)
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding,
            QtWidgets.QSizePolicy.Expanding
        )

    def fill_table(self):
        self.fill_header()
        self.fill_step_data()
        self.fill_channel_data()
        if self.table.columnCount() > 0:
            self.table.setColumnWidth(0, 100)
        if self.nbSteps + 1 < self.table.columnCount():
            self.table.setColumnWidth(self.nbSteps + 1, 60)
        if self.nbSteps + 2 < self.table.columnCount():
            self.table.setColumnWidth(self.nbSteps + 2, 40)
        for col in self.status_block_cols:
            if col < self.table.columnCount():
                self.table.horizontalHeader().setSectionResizeMode(col, QtWidgets.QHeaderView.Stretch)
        self.table.horizontalHeader().setMinimumSectionSize(35)

    def fill_header(self):
        title_item = self._create_static_item("Digital Outputs Controller (in μs)")
        self.table.setItem(0, 0, title_item)
        self.table.setSpan(0, 0, 1, self.table.columnCount())
        for j in range(self.nbSteps):
            if j + 1 < self.table.columnCount():
                item = self._create_static_item(str(j+1))
                self.table.setItem(1, j+1, item)
        for col in [0, self.nbSteps+1, self.nbSteps+2]:
            if col < self.table.columnCount():
                self.table.setItem(1, col, self._create_static_item(""))

    def fill_step_data(self):
        if self.table.columnCount() > 0:
            self.table.setItem(2, 0, self._create_static_item("Action"))
        if self.nbSteps + 1 < self.table.columnCount():
            self.table.setItem(2, self.nbSteps+1, self._create_static_item("Channel"))
        if self.nbSteps + 2 < self.table.columnCount():
            self.table.setItem(2, self.nbSteps+2, self._create_static_item("Invert"))
        for j in range(self.nbSteps):
            col = j + 1
            if col >= self.table.columnCount():
                continue
            val = ""
            if (isinstance(self.labelStepDAOChart, np.ndarray) and 
                len(self.labelStepDAOChart) > 0 and 
                j < len(self.labelStepDAOChart[0])):
                val = str(self.labelStepDAOChart[0][j])
            item = QtWidgets.QTableWidgetItem(val)
            item.setTextAlignment(QtCore.Qt.AlignCenter)
            item.setData(QtCore.Qt.UserRole, ("step_name", j))
            item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsEditable | QtCore.Qt.ItemIsSelectable)
            self.table.setItem(2, col, item)
        if self.table.columnCount() > 0:
            self.table.setItem(3, 0, self._create_static_item(""))
        if self.nbSteps + 1 < self.table.columnCount():
            invert_item = self._create_static_item("Inverted Channels")
            self.table.setItem(3, self.nbSteps+1, invert_item)
            self.table.setSpan(3, self.nbSteps+1, 1, 2)
        for j in range(self.nbSteps):
            col = j + 1
            if col >= self.table.columnCount():
                continue
            val = 0
            if (isinstance(self.timeInstructionDO, np.ndarray) and 
                len(self.timeInstructionDO) > 0 and 
                j < len(self.timeInstructionDO[0])):
                val = int(self.timeInstructionDO[0][j])
            item = QtWidgets.QTableWidgetItem(str(val))
            item.setTextAlignment(QtCore.Qt.AlignCenter)
            item.setData(QtCore.Qt.UserRole, ("time", j))
            item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsEditable | QtCore.Qt.ItemIsSelectable)
            self.table.setItem(3, col, item)

    def fill_channel_data(self):
        for i in range(self.nbChannelsDO):
            row = 4 + i
            if row >= self.table.rowCount():
                continue
            if 0 < self.table.columnCount():
                val = ""
                if (isinstance(self.labelActionDOChart, np.ndarray) and 
                    len(self.labelActionDOChart) > 0 and 
                    i < len(self.labelActionDOChart[0])):
                    val = str(self.labelActionDOChart[0][i])
                item = QtWidgets.QTableWidgetItem(val)
                item.setTextAlignment(QtCore.Qt.AlignCenter)
                item.setData(QtCore.Qt.UserRole, ("action_name", i))
                item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsEditable | QtCore.Qt.ItemIsSelectable)
                self.table.setItem(row, 0, item)
            for j in range(self.nbSteps):
                col = j + 1
                if col >= self.table.columnCount():
                    continue
                state = 0
                try:
                    if (isinstance(self.timeInstructionDO, np.ndarray) and 
                        self.timeInstructionDO.ndim >= 2 and
                        len(self.timeInstructionDO) > i+1 and 
                        j < len(self.timeInstructionDO[i+1])):
                        state = int(self.timeInstructionDO[i+1][j])
                except (IndexError, ValueError):
                    state = 0
                item = QtWidgets.QTableWidgetItem("")
                item.setData(QtCore.Qt.UserRole, state)          
                item.setData(QtCore.Qt.UserRole + 1, int(i))     
                item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
                self.table.setItem(row, col, item)
                self.table.model().dataChanged.emit(
                    self.table.model().index(row, col),
                    self.table.model().index(row, col)
                )
            col = self.nbSteps + 1
            if col < self.table.columnCount():
                if i // 8 == 0:
                    chan_text = f"DIO A{i%8}"
                elif i // 8 == 1:
                    chan_text = f"DIO B{i%8}"
                else:
                    chan_text = f"DIO C{i%8}"
                self.table.setItem(row, col, self._create_static_item(chan_text))
            col = self.nbSteps + 2
            if col < self.table.columnCount():
                cb = QtWidgets.QCheckBox()
                cb_state = 0
                try:
                    if (isinstance(self.invertDOChart, np.ndarray) and 
                        self.invertDOChart.ndim >= 2 and
                        len(self.invertDOChart) > 0 and 
                        i < len(self.invertDOChart[0])):
                        cb_state = int(self.invertDOChart[0][i])
                except (IndexError, ValueError):
                    cb_state = 0
                cb.setChecked(bool(cb_state))
                cb.stateChanged.connect(lambda s, idx=i: self.on_checkbox_change(s, idx))
                self.table.setCellWidget(row, col, cb)

    def bind_signals(self):
        self.table.cellClicked.connect(self.on_status_block_click)
        self.table.itemChanged.connect(self.on_item_changed)
        self.table.mousePressEvent = self.on_mouse_press
        self.table.mouseMoveEvent = self.on_mouse_move
        self.table.mouseReleaseEvent = self.on_mouse_release
        self.table.keyPressEvent = self.on_key_press

    def on_mouse_press(self, event):
        pos = event.pos()
        item = self.table.itemAt(pos)
        if item and item.data(QtCore.Qt.UserRole) is not None and item.data(QtCore.Qt.UserRole + 1) is not None:
            self.is_dragging = True
            self.drag_start_pos = pos
            self.drag_start_item = item
            if not (event.modifiers() & (QtCore.Qt.ControlModifier | QtCore.Qt.ShiftModifier)):
                self.table.clearSelection()
                item.setSelected(True)
        QtWidgets.QTableWidget.mousePressEvent(self.table, event)

    def on_mouse_move(self, event):
        if self.is_dragging and self.drag_start_pos:
            current_pos = event.pos()
            top_left = self.table.indexAt(self.drag_start_pos)
            bottom_right = self.table.indexAt(current_pos)
            if top_left.isValid() and bottom_right.isValid():
                min_row = min(top_left.row(), bottom_right.row())
                max_row = max(top_left.row(), bottom_right.row())
                min_col = min(top_left.column(), bottom_right.column())
                max_col = max(top_left.column(), bottom_right.column())
                selection_range = QtWidgets.QTableWidgetSelectionRange(
                    min_row, min_col, max_row, max_col
                )
                self.table.setRangeSelected(selection_range, True)
        QtWidgets.QTableWidget.mouseMoveEvent(self.table, event)

    def on_mouse_release(self, event):
        self.is_dragging = False
        self.drag_start_pos = None
        self.drag_start_item = None
        QtWidgets.QTableWidget.mouseReleaseEvent(self.table, event)

    def on_status_block_click(self, row, col):
        item = self.table.item(row, col)
        if not item:
            return
        state_data = item.data(QtCore.Qt.UserRole)
        line_idx_data = item.data(QtCore.Qt.UserRole + 1)
        if state_data is None or line_idx_data is None:
            return
        current_state = int(state_data) if isinstance(state_data, (int, np.integer, str)) and str(state_data).isdigit() else 0
        new_state = 1 if current_state == 0 else 0
        selected_items = [
            i for i in self.table.selectedItems()
            if i.data(QtCore.Qt.UserRole) is not None and i.data(QtCore.Qt.UserRole + 1) is not None
        ]
        if not selected_items:
            selected_items = [item]
        self.table.blockSignals(True)
        try:
            for selected_item in selected_items:
                selected_item.setData(QtCore.Qt.UserRole, new_state)
                self.update_state_in_array(selected_item, new_state)
        finally:
            self.table.blockSignals(False)
        self.table.viewport().update()

    def update_state_in_array(self, item, new_state):
        row = item.row()
        col = item.column()
        if row not in self.status_block_rows or col not in self.status_block_cols:
            return
        i = row - 4
        j = col - 1
        try:
            if (isinstance(self.timeInstructionDO, np.ndarray) and 
                self.timeInstructionDO.ndim >= 2 and
                i+1 < self.timeInstructionDO.shape[0] and 
                j < self.timeInstructionDO.shape[1]):
                self.timeInstructionDO[i+1][j] = int(new_state)
        except (IndexError, ValueError, TypeError) as e:
            print(f"更新状态数组失败: {e}")

    def on_item_changed(self, item):
        if not item:
            return
        if item.data(QtCore.Qt.UserRole) is not None and item.data(QtCore.Qt.UserRole + 1) is not None:
            return
        new_value = item.text().strip()
        selected_items = self.table.selectedItems()
        self.table.blockSignals(True)
        try:
            if len(selected_items) > 1:
                for selected_item in selected_items:
                    if selected_item == item:
                        continue
                    if (selected_item.flags() & QtCore.Qt.ItemIsEditable and 
                        selected_item.data(QtCore.Qt.UserRole + 1) is None):
                        data_info = selected_item.data(QtCore.Qt.UserRole)
                        if isinstance(data_info, tuple) and data_info[0] == "time":
                            final_value = str(int(new_value)) if new_value.isdigit() else "0"
                        else:
                            final_value = new_value
                        selected_item.setText(final_value)
                        self.sync_item_to_array(selected_item, final_value)
            else:
                self.sync_item_to_array(item, new_value)
        finally:
            self.table.blockSignals(False)

    def sync_item_to_array(self, item, value):
        data_info = item.data(QtCore.Qt.UserRole)
        if not isinstance(data_info, tuple) or len(data_info) < 2:
            return
        try:
            item_type, idx = data_info
            idx = int(idx)
        except (ValueError, TypeError):
            return
        try:
            if item_type == "step_name":
                if (isinstance(self.labelStepDAOChart, np.ndarray) and 
                    self.labelStepDAOChart.ndim >= 2 and
                    len(self.labelStepDAOChart) > 0 and 
                    idx < len(self.labelStepDAOChart[0])):
                    self.labelStepDAOChart[0][idx] = value
            elif item_type == "action_name":
                if (isinstance(self.labelActionDOChart, np.ndarray) and 
                    self.labelActionDOChart.ndim >= 2 and
                    len(self.labelActionDOChart) > 0 and 
                    idx < len(self.labelActionDOChart[0])):
                    self.labelActionDOChart[0][idx] = value
            elif item_type == "time":
                if (isinstance(self.timeInstructionDO, np.ndarray) and 
                    self.timeInstructionDO.ndim >= 2 and
                    len(self.timeInstructionDO) > 0 and 
                    idx < len(self.timeInstructionDO[0])):
                    self.timeInstructionDO[0][idx] = int(value) if value.isdigit() else 0
        except (IndexError, ValueError) as e:
            print(f"同步单元格数据失败: {e}")

    def on_checkbox_change(self, state, idx):
        try:
            if (isinstance(self.invertDOChart, np.ndarray) and 
                self.invertDOChart.ndim >= 2 and
                len(self.invertDOChart) > 0 and 
                idx < len(self.invertDOChart[0])):
                self.invertDOChart[0][idx] = 1 if state == QtCore.Qt.Checked else 0
        except (IndexError, ValueError) as e:
            print(f"更新复选框状态失败: {e}")

    def on_key_press(self, event):
        if event.key() == QtCore.Qt.Key_Space:
            selected_items = self.table.selectedItems()
            if selected_items:
                first_state_item = None
                for item in selected_items:
                    if (item.data(QtCore.Qt.UserRole) is not None and 
                        item.data(QtCore.Qt.UserRole + 1) is not None):
                        first_state_item = item
                        break
                if first_state_item:
                    current_state = first_state_item.data(QtCore.Qt.UserRole) or 0
                    current_state = int(current_state) if isinstance(current_state, (int, np.integer)) else 0
                    new_state = 1 if current_state == 0 else 0
                    self.table.blockSignals(True)
                    try:
                        for item in selected_items:
                            if (item.data(QtCore.Qt.UserRole) is not None and 
                                item.data(QtCore.Qt.UserRole + 1) is not None):
                                item.setData(QtCore.Qt.UserRole, new_state)
                                self.update_state_in_array(item, new_state)
                    finally:
                        self.table.blockSignals(False)
                    self.table.viewport().update()
                    event.accept()
                    return
        QtWidgets.QTableWidget.keyPressEvent(self.table, event)

    def _create_static_item(self, text):
        item = QtWidgets.QTableWidgetItem(text)
        item.setTextAlignment(QtCore.Qt.AlignCenter)
        item.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
        return item

# ===================== 测试入口 =====================
if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    nbChannelsDO = 6
    nbSteps = 8
    labelActionDOChart = np.asarray([["Action0","Action1","Action2","Action3","Action4","Action5"]], dtype=np.str_)
    labelStepDAOChart = np.asarray([["Step1","Step2","Step3","Step4","Step5","Step6","Step7","Step8"]], dtype=np.str_)
    timeInstructionDO = np.zeros((nbChannelsDO+1, nbSteps), dtype=int)
    invertDOChart = np.zeros((1, nbChannelsDO), dtype=int)
    window = PanelDO(
        None, labelActionDOChart, labelStepDAOChart,
        timeInstructionDO, invertDOChart, nbChannelsDO, nbSteps
    )
    window.resize(1200, 700)
    window.setWindowTitle("DO Panel - 状态格颜色+间隔调整版")
    window.show()
    sys.exit(app.exec_())