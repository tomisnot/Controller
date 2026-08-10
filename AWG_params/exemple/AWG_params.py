# -*- coding: utf-8 -*-
"""
Created on Mon Sep  9 17:53:31 2024

@author: basti
"""
import numpy as np



class AWG_Pulse_parameters:
    """
    Parameters for the AWG GUI.
    
    Important information :
        To add a general parameters :   - add its name in self.general_params
                                        - add its initial value in self.init_general
                                        - unwrap correctly general_params in generate_time and generate_waveform
        
        To add a pulse shape :  - add its name in self.pulse_shapes
                                - add a section at its name in self.params with the names of its parameters
                                - add a section at its name in self.init_values with the initial values of its parameters
                                - in generate_waveform, add an if to apprpriately calculate the waveform
    
    
    When I change something here, when do we see it on the GUI ?:
        - change of general parameters -> need to restart the full GUI
        - add a pulse shape or change init parameters -> add a new pulse (be careful the old pulse will not be updated)
    
    
    """
    def __init__(self):
        
        self.params = dict()
        self.init_values = dict()
        
        self.pulse_shapes = ["--choose--", "Gaussian", "Square", "Exp Ramp", "Rational ramp" ]
        self.current_pulse_shape = "--choose--"
        
        # General parameters (names and initial values)
        self.general_params = ["Sample rate (MHz)", "Steady Amplitude (Vpp)", "Steady Frequency (MHz)"]
        self.init_general = [200, 1.0, 100.0]
        
        # Choose (names and initial values)
        self.params["--choose--"] = []
        self.init_values["--choose--"] = []
        
        
        # Gaussian (names and initial values)
        self.params["Gaussian"] = ["frequency (MHz)", "phase (rad)", "sigma (µs)", "t0 (µs)", "offset (V)", "amplitude (V)"]
        self.init_values["Gaussian"] = [16,0,5,0,0,1]
        
        
        # Square (names and initial values)
        self.params["Square"] = ["frequency (MHz)", "phase (rad)", "duration (µs)", "t0 (µs)", "offset (V)", "amplitude (V)"]
        self.init_values["Square"] = [10,0,5,0, 0,1]
        
        
        self.memory_general = self.init_general.copy()
        self.memory_values = self.init_values.copy()
        
        
    def generate_time(self, t_end, general_params):
        """
        Function generate the time array for calculation of waveform
        
        """
        sample_rate, steady_amp, steady_freq = general_params
        
        time = np.arange(0, t_end, 1/sample_rate) # in us
        return time
    
    def generate_waveform(self, time, t_center, pulse_shape, params, general_params, accum_phase, pulse_duration):
        """
        Function generating the waveform of a pulse.
        """
        sample_rate, steady_amp, steady_freq = general_params
        
        if pulse_shape == "--choose--":
            waveform = time*0
        
        elif pulse_shape == "Gaussian":
            freq, phase, sigma, t0, offset, amplitude = params
            
            waveform = amplitude*np.exp(-(time - (t_center + t0))**2/(2*sigma**2))*np.sin(freq*time + phase) + offset
            
        elif pulse_shape == "Square":
            freq, phase, duration, t0, offset, amplitude = params
            
            waveform = amplitude*np.heaviside(time-(t0+t_center), 1)*np.heaviside(duration - (time-(t0+t_center)), 1)*np.sin(freq*time + phase) + offset
            
        return waveform, accum_phase
        
    def get_params(self):
        params = dict()
        params["Pulse_shape"] = self.current_pulse_shape
        for i in range(len(self.params[self.current_pulse_shape])):
            params[self.params[self.current_pulse_shape][i]] = self.memory_values[self.current_pulse_shape][i]
        
        return params
    
    
    def get_general_params(self):
        general_params = dict()
        for i in range(len(self.general_params)):
            general_params[self.general_params[i]] = self.memory_general[i]
        
        return general_params
        
        
def inverse_transfer_function(amplitude, V_max):
    '''inverse transfer function of an AOM
    amplitude is the desired optical amplitude I/I_max and V_max is the voltage at which the AOM saturates and outputs I_max'''
    alpha = np.pi / 2 / V_max
    if amplitude<1:
        return np.arcsin(np.sqrt(amplitude)) / alpha
    else:
        return V_max

    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    