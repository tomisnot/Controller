# AWG_params_VSG.py
# -*- coding: utf-8 -*-
"""
Created on Mon Sep  9 17:53:31 2024

@author: basti
"""
import numpy as np
from scipy.special import erf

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
        
        self.pulse_shapes = ["--choose--", "Gaussian", "Square", "2 Gaussian"]
        self.current_pulse_shape = "--choose--"
        
        # General parameters (names and initial values)
        self.general_params = ["Amplitude (dBm)", "Carrier frequency (GHz)", "Carrier phase (deg)", "External delay (us)", "Sample rate (GHz)"]
        self.init_general = [1, 16.744380, 100, 6, 1.2]
        
        # Choose (names and initial values)
        self.params["--choose--"] = []
        self.init_values["--choose--"] = []
        
        
        # Gaussian (names and initial values)
        self.params["Gaussian"] = ["detuning (MHz)", "phase (deg)", "duration (ns)", "t0 (ns)", "offset (%)", "amplitude (%)", "light shift (MHz)"]
        self.init_values["Gaussian"] = [0,0,100,150,0,1,0]
        
        #2 Gaussian (names and initial values)
        self.params["2 Gaussian"] = [ "t0 (ns)", "duration (ns)", "detuning 1 (MHz)", "phase 1 (deg)", "amplitude 1 (%)", "light shift 1 (MHz)", "detuning 2 (MHz)", "phase 2 (deg)", "amplitude 2 (%)", "light shift 2 (MHz)"]
        self.init_values["2 Gaussian"] = [100,150,0,0,1,0,0,0,1,0]
        
        # Square (names and initial values)
        self.params["Square"] = ["frequency (MHz)", "phase (deg)", "duration (ns)", "t0 (ns)", "offset (%)", "amplitude (%)", "light shift (MHz)"]
        self.init_values["Square"] = [0,0,100,0, 0,1,0]
        
        
        self.memory_general = self.init_general.copy()
        self.memory_values = self.init_values.copy()
        
        
    def generate_time(self, t_end, general_params):
        """
        Function generate the time array for calculation of waveform
        
        """
        global_amplitude, f_carrier, phase_carrier, ext_delay, sample_rate = general_params
        
        time = np.arange(0, t_end, 1/sample_rate) # in ns
        return time
    
    def generate_waveform(self, time, t_start, pulse_shape, params, general_params, accum_phase, pulse_duration):
        """
        Function generating the waveform of a pulse.
        """
        global_amplitude, f_carrier, phase_carrier, ext_delay, sample_rate = general_params
        
        if pulse_shape == "--choose--":
            I = time*0
            Q = time*0

        if pulse_shape == "Gaussian" or pulse_shape == "Square":
            freq, phase, duration, t0, offset, amplitude, light_shift = params
            freq *= 1e-3 # everything in VSG waveform is computed in GHz (/ ns)
            light_shift *= 1e-3  # everything in VSG waveform is computed in GHz (/ ns)
            t = time - (t_start + t0) # Compute the waveform at the right time (t_start) adding the desired offset (t0)
            
            if pulse_shape == "Gaussian":
                sigma = duration/np.sqrt(2*np.pi)
                envelope = amplitude*np.exp(-t**2/(2*sigma**2))
                envelope = envelope * np.heaviside((time-t_start), 1) # The pulse start after t_start (because accum phase given as argument is computed up to t_start)
                envelope = envelope * np.heaviside((pulse_duration-(time-t_start)), 1) # phase will be computed up to t_start + duration
            
                dynamical_phase = np.sqrt(np.pi)/2 * sigma * (erf(t/sigma) - erf(-t0/sigma)) * light_shift * 2 * np.pi # accumulated phase due to the light shift created by the MW, here to compensated light shift            

            elif pulse_shape == "Square":
                envelope = amplitude*np.heaviside(t, 1)*np.heaviside(duration - t, 1)
                envelope = envelope * np.heaviside((time-t_start), 1) # The pulse start after t_start (because accum phase given as argument is computed up to t_start)
                envelope = envelope * np.heaviside((pulse_duration-(time-t_start)), 1) # phase will be computed up to t_start + duration             
                dynamical_phase = envelope**2 * light_shift * 2 * np.pi * t # accumulated phase due to the light shift created by the MW, here to compensated light shift

            normal_phase = freq*(time-t_start) * 2 * np.pi + phase/180 * np.pi   # the normal phase evolution due to oscillating MW
            
            I = envelope*np.cos(accum_phase + dynamical_phase + normal_phase) + offset
            Q = envelope*np.sin(accum_phase + dynamical_phase + normal_phase) + offset  # consistent with VSG convention
            
            accum_phase += pulse_duration * freq * 2 * np.pi # normal accumulation of the phase
            accum_phase += light_shift * amplitude * duration * 2 * np.pi # area of the gaussian * light shift for the phase accumulated due to the dynamical light shift
        
        elif pulse_shape == "2 Gaussian":
             t0, duration, freq1, phase1, amplitude1, light_shift1, freq2, phase2, amplitude2, light_shift2 = params
             freq1 *= 1e-3
             light_shift1 *= 1e-3
             freq2 *= 1e-3
             light_shift2 *= 1e-3
             t = time - (t_start + t0)
             
             sigma = duration/np.sqrt(2*np.pi)
             envelope1 = amplitude1*np.exp(-t**2/(2*sigma**2)) * np.heaviside((time-t_start), 1) * np.heaviside((pulse_duration-(time-t_start)), 1)
             envelope2 = amplitude2*np.exp(-t**2/(2*sigma**2)) * np.heaviside((time-t_start), 1) * np.heaviside((pulse_duration-(time-t_start)), 1)
             
             dynamical_phase1 = np.sqrt(np.pi)/2 * sigma * (erf(t/sigma) - erf(-t0/sigma)) * light_shift * 2 * np.pi # accumulated phase due to the light shift created by the MW, here to compensated light shift
             normal_phase1 = freq1*(time-t_start) * 2 * np.pi + phase1/180 * np.pi   # the normal phase evolution due to oscillating MW
             dynamical_phase2 = np.sqrt(np.pi)/2 * sigma * (erf(t/sigma) - erf(-t0/sigma)) * light_shift * 2 * np.pi # accumulated phase due to the light shift created by the MW, here to compensated light shift
             normal_phase2 = freq2*(time-t_start) * 2 * np.pi + phase2/180 * np.pi   # the normal phase evolution due to oscillating MW       
            
             I = envelope1*np.cos(accum_phase + dynamical_phase1 + normal_phase1) + envelope2*np.cos(accum_phase + dynamical_phase2 + normal_phase2)
             Q = envelope1*np.sin(accum_phase + dynamical_phase1 + normal_phase1) + envelope2*np.sin(accum_phase + dynamical_phase2 + normal_phase2)  # consistent with VSG convention
            
             accum_phase += pulse_duration * (freq1+freq2) * 2 * np.pi # normal accumulation of the phase
             accum_phase += light_shift1 * amplitude1 * duration * 2 * np.pi  + light_shift2 * amplitude2 * duration * 2 * np.pi# area of the gaussian * light shift for the phase accumulated due to the dynamical light shift
            
        return I, Q, accum_phase
        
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
    


    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    