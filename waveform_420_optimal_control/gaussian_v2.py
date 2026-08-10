'''
3 linear steps adiabatic passage. 

we use power_sweep_eff to mimic the effective, measured, response of the AOM
-> when doing a linear amplitude slope of power 
-> we see 'nothing' during the first half
-> then we see a slope twice bigger
'''
import numpy as np

parameter_list = [
    'light_shift',
    'P0',
    't_max',
    'amplitude',
    'f0',
    'sigma',
    't_center',
    
    ]

parameter_initial = [
    0.,
    2.0,
    8.0,
    0.293,
    110.0,
    0.25,
    1.5
    ]
    
def power_sweep(t,args):
    '''
    Simple gaussian enveloppe for the power
    centered in t0
    '''
    
    t_center = args['t_center']
    sigma = args['sigma']
    
    ampl = 1*np.exp(-(t-t_center)**2/2/sigma**2)
    power = ampl**2
    return power
    

def power_sweep_eff(t,args):
    '''
    Simple gaussian enveloppe for the power
    centered in t0
    '''
    
    t_center = args['t_center']
    sigma = args['sigma']
    
    ampl = 1*np.exp(-(t-t_center)**2/2/sigma**2)
    power = ampl**2
    return power
    

    
    
def freq_sweep(t,args):
    
    f0 = args['f0']
    freq = f0
    return freq
