# -*- coding: utf-8 -*-
"""
Created on Wed Mar 31 14:30:05 2021

@author: CHADOQ
"""

import numpy as np

parameter_list = [
    't_max',
    'amplitude',
    'f0',
    'f_cut',
    'f_deexc',
    'sigma',
    't_center',
    't_adjust',
    't_delay',
    't_deexcitation',
    't_cut',
    'ratio_deexc',
    't_ramp_deexc',
    ]

parameter_initial = [
    30.0,
    0.34,
    105.0,
    120.0,
    105.0,
    0.25,
    1.25,
    0.6,
    0.7,
    30.0,
    0.5,
    1.0,
    0.0,
    ]
    
def power_sweep(t,args):
    '''
    Simple gaussian enveloppe for the power
    centered in t0
    '''
    
    t_center = args['t_center']
    sigma = args['sigma']
    t_delay = args['t_delay']
    t_adjust = args['t_adjust']
    t_deexcitation = args['t_deexcitation']
    t_cut = args['t_cut']
    ratio_deexc = args['ratio_deexc']
    t_ramp_deexc = args['t_ramp_deexc']

    
    ampl = 1*np.exp(-(t-t_center)**2/2/sigma**2)
    if t>t_delay+t_center+t_adjust and t<t_delay+t_center+t_deexcitation+t_adjust+t_ramp_deexc:
        if t>t_delay+t_center+t_adjust+t_ramp_deexc:
            ampl+=1*ratio_deexc
        else:
            ampl += ratio_deexc*np.sqrt((t-(t_delay+t_center+t_adjust))*1/t_ramp_deexc)
    elif abs(t-t_center) > t_cut:
        ampl = 0
    power = ampl**2
    return power
    

def power_sweep_eff(t,args):
    '''
    Simple gaussian enveloppe for the power
    centered in t0
    '''
    
    t_center = args['t_center']
    sigma = args['sigma']
    t_delay = args['t_delay']
    t_adjust = args['t_adjust']
    t_deexcitation = args['t_deexcitation']
    t_cut = args['t_cut']
    ratio_deexc = args['ratio_deexc']
    t_ramp_deexc = args['t_ramp_deexc']
    
    ampl = 1*np.exp(-(t-t_center)**2/2/sigma**2)
    if t>t_delay+t_center+t_adjust and t<t_delay+t_center+t_deexcitation+t_adjust+t_ramp_deexc:
        if t>t_delay+t_center+t_adjust+t_ramp_deexc:
            ampl+=1*ratio_deexc
        else:
            ampl += ratio_deexc*np.sqrt((t-(t_delay+t_center+t_adjust))*1/t_ramp_deexc)
    elif abs(t-t_center) > t_cut:
        ampl = 0
    power = ampl**2
    return power
    
    
    
def freq_sweep(t,args):
    
    f0 = args['f0']
    f_cut = args['f_cut']
    f_deexc = args['f_deexc']
    t_center = args['t_center']
    t_delay = args['t_delay']
    t_adjust = args['t_adjust']
    t_cut = args['t_cut']
    if abs(t-t_center) > t_cut and t < t_delay+t_center+t_adjust:        
        freq = f_cut
    elif t > t_delay+t_center+t_adjust:
        freq = f_deexc
    else:
        freq = f0
    return freq
