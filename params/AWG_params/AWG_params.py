# AWG_params.py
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
        
        self.pulse_shapes = ["--choose--", "Gaussian", "Square", "Exp Ramp", "Exp Ramp Mirror", "Rational ramp"]
        self.current_pulse_shape = "--choose--"
        
        # General parameters (names and initial values)
        self.general_params = ["Sample rate (MHz)", "Steady Amplitude (Vpp)", "Steady Frequency (MHz)", "Start Frequency (MHz)", "Stop Frequency (MHz)", "Sweep time (µs)"]
        self.init_general = [2400, 1.0, 100.0, 100,150,1000]
        
        # Choose (names and initial values)
        self.params["--choose--"] = []
        self.init_values["--choose--"] = []
        
        
        # Gaussian (names and initial values)
        self.params["Gaussian"] = ["frequency (MHz)", "phase (deg)", "duration (µs)", "t0 (µs)", "offset (V)", "amplitude (V)", "light shift (MHz)"]
        self.init_values["Gaussian"] = [100,0,2,2.5,0,1,0]
        
        # Square (names and initial values)
        self.params["Square"] = ["frequency (MHz)", "phase (deg)", "duration (µs)", "t0 (µs)","offset (V)", "amplitude (V)", "light shift (MHz/V)"]
        self.init_values["Square"] = [100,0,4,0, 0,1,0]

        # Exp ramp (names and initial values)
        self.params["Exp Ramp"] = ["frequency (MHz)", "phase (deg)", "tau (µs)", "t0 (µs)", "offset (V)", "amplitude (V)", "light shift (MHz/V)"]
        self.init_values["Exp Ramp"] = [100,0,2,0,0,1,0]

        # Exp ramp mirror (names and initial values)
        self.params["Exp Ramp Mirror"] = ["frequency (MHz)", "phase (deg)", "tau (µs)", "t0 (µs)", "t_mirror (µs)", "offset (V)", "amplitude (V)"]
        self.init_values["Exp Ramp Mirror"] = [100,0,2,0,6,0,1]       
        
        # Rational ramp (names and initial values)
        self.params["Rational ramp"] = ["frequency (MHz)", "phase (deg)", "alpha", "T_end (µs)", "t0 (µs)", "offset (V)", "amplitude (V)"]
        self.init_values["Rational ramp"] = [100,0,2,3,0,0,1]

        self.memory_general = self.init_general.copy()
        self.memory_values = self.init_values.copy()
        
        
    def generate_time(self, t_end, general_params):
        """
        Function generate the time array for calculation of waveform
        
        """
        sample_rate, steady_amp, steady_freq, start_freq, stop_freq, sweep_time = general_params
        
        time = np.arange(0, t_end, 1/sample_rate) # in us
        return time
    
    def generate_waveform(self, time, t_start, pulse_shape, params, general_params, accum_phase, pulse_duration):
        """
        Function generating the waveform of a pulse.
        pulse duration is the duration between t_start of this pulse and t_start of the next pulse
        """
        sample_rate, steady_amp, steady_freq, start_freq, stop_freq, sweep_time = general_params
        
        if pulse_shape == "--choose--":
            waveform = time*0

        elif pulse_shape == "Gaussian" or pulse_shape == "Square":
            freq, phase, duration, t0, offset, amplitude, light_shift = params
            t = time - (t_start + t0) # Compute the waveform at the right time (t_start) adding the desired offset (t0)

            if pulse_shape == "Gaussian":
                sigma = duration/np.sqrt(2*np.pi)
                if sigma == 0:
                    envelope = 0*t
                else:
                    envelope = amplitude*np.exp(-t**2/(2*sigma**2))

                envelope = envelope * np.heaviside((time-t_start), 1) # The pulse start after t_start (because accum phase given as argument is computed up to t_start)
                dynamical_phase = np.sqrt(np.pi)/2 * sigma * (erf(t/sigma) - erf(-t0/sigma)) * light_shift * 2 * np.pi # accumulated phase due to the light shift created by the MW, here to compensated light shift           

                
            elif pulse_shape == "Square":
                envelope = amplitude*np.heaviside(t, 1)*np.heaviside(duration - t, 1)
                envelope = envelope * np.heaviside((time-t_start), 1) # The pulse start after t_start (because accum phase given as argument is computed up to t_start)
                dynamical_phase = envelope**2 * light_shift * 2 * np.pi * t # accumulated phase due to the light shift created by the MW, here to compensated light shift
                
            normal_phase = freq*(time-t_start) * 2 * np.pi + phase/180 * np.pi # the normal phase evolution due to oscillating MW with phase offset, here we must take time and not t to maintain coherence between pulses

            waveform = envelope*np.sin(accum_phase + dynamical_phase + normal_phase) + offset

            accum_phase += pulse_duration * freq * 2 * np.pi # normal accumulation of the phase
            accum_phase += light_shift * amplitude * duration * 2 * np.pi # area of the gaussian * light shift for the phase accumulated due to the dynamical light shift
 
        elif pulse_shape == "Exp Ramp":
            freq, phase, tau, t0, offset, amplitude, light_shift = params
            t = time - (t_start + t0) # Compute the waveform at the right time (t_start) adding the desired offset (t0)

            envelope = amplitude*np.exp(-t/tau)
            envelope = envelope * np.heaviside(t, 1) # The pulse start after t_start + t0

            normal_phase = freq*(time-t_start) * 2 * np.pi + phase/180 * np.pi # the normal phase evolution due to oscillating MW
            dynamical_phase = 0
            
            waveform = envelope*np.sin(accum_phase + normal_phase + dynamical_phase) + offset

            accum_phase += pulse_duration * freq * 2 * np.pi # normal accumulation of the phase
            accum_phase += light_shift * amplitude * tau * 2 * np.pi

        elif pulse_shape == "Exp Ramp Mirror":
            freq, phase, tau, t0, t_mirror, offset, amplitude = params
            t = time - (t_start + t0) # Compute the waveform at the right time (t_start) adding the desired offset (t0)

            envelope = amplitude*np.exp(-t/tau) + amplitude*np.exp((t - 2 * t_mirror)/tau)
            envelope = envelope * np.heaviside(t, 1) # The pulse start after t_start + t0
            envelope = envelope * np.heaviside((2*t_mirror - t), 1) # The pulse end before t_start + t0 + 2 t_mirror

            normal_phase = freq*(time-t_start) * 2 * np.pi + phase/180 * np.pi # the normal phase evolution due to oscillating MW, here we must take time and not t to maintain coherence between pulses
            dynamical_phase = 0
            
            waveform = envelope*np.sin(accum_phase + normal_phase + dynamical_phase) + offset

            accum_phase += pulse_duration * freq * 2 * np.pi # normal accumulation of the phase
            accum_phase += 0 # DYNAMICAL LIGHT NOT COMPUTED


        elif pulse_shape == "Rational ramp":
            freq, phase, alpha, T_end, t0, offset, amplitude = params
            t = time - (t_start + t0) # Compute the waveform at the right time (t_start) adding the desired offset (t0)

            envelope = amplitude*((T_end - t)/(T_end - (1-alpha)*t))
            envelope = envelope * np.heaviside(t, 1) # The pulse start after t_start + t0
            envelope = envelope * np.heaviside(T_end-t, 1)

            normal_phase = freq*(time-t_start) * 2 * np.pi + phase/180 * np.pi # the normal phase evolution due to oscillating MW
            dynamical_phase = 0

            waveform = envelope*np.sin(accum_phase + normal_phase + dynamical_phase) + offset

            accum_phase += pulse_duration * freq * 2 * np.pi # normal accumulation of the phase
            accum_phase += 0 # DYNAMICAL LIGHT NOT COMPUTED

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
        
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    