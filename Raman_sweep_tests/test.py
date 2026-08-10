import numpy as np
import pyvisa

awg = "USB0::0xF4EC::0x1101::SDG6XFCQ6R0607::0::INSTR"


rm = pyvisa.ResourceManager()


inst = rm.open_resource((awg))

inst.write('C2:BSWV FRQ,123456')

#awg.timeout = 5000
#awg.write('*IDN?')
#ID = awg.read()
#self.info_AWG.setText(ID)
#awg.close()