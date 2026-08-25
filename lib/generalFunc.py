# -*- coding: utf-8 -*-
"""
Created on Mon Apr 18 09:19:08 2016

@author: Sylvain

Some general functions :

- save
- load
"""

import numpy as np
from scipy.interpolate import interp2d

def save(filename,data,header = 'header'):
    '''
    Save the data list as
        #header
        data[0][0]  data[0][1]   data[0][2] ...
        data[1][0]  data[1][1]   data[1][2] ...

     all tab-separated
    '''
    if header :
        #Check that the header finished with a \n
        if not( header.endswith('\n') ) :
            header += '\n'

    with open(filename, 'w') as f :
        if header :
            f.write(header)
        for line in data :
            msg = ''
            firstWord = True
            for word in line :
                if firstWord :
                    msg += str(word)
                    firstWord = False
                else :
                    msg += '\t' + str(word)
            msg += '\n'
            f.write(msg)
    f.close()

def load(filename, header_return = False):
    '''
    Load the data in the file into a list
    '''

    data_list = []
    with open(filename,'r') as f:
        #Get the header
        header = next(f)
        #Get the datas
        for line in f :
            #strip() removes the \n, split('\t') return a list whose elements where separated by a \t
            data_list.append(line.strip().split('\t'))
    f.close()

    if header_return :
        return data_list, header
    else :
        return data_list
        
        
def load_without_header(filename):
    '''
    Load the data in the file into a list
    '''

    data_list = []
    with open(filename,'r') as f:
        #Get the datas
        for line in f :
            #strip() removes the \n, split('\t') return a list whose elements where separated by a \t
            data_list.append(line.strip().split('\t'))
    f.close()

    return data_list

def loadInterpolatingFunctions():
    '''
    Load the interpolating functions

    1) Create a fake interpolating function.
        Example :
         fake_interpolate = interp2d(xfake,yfake,zfake)

    2) Change the interpolating coefficients by the one we saved.
        Example :
            fake_interpolate.tck = tck_saved

        The tck instance of the interp2d object is the heart of the interpolating
        function. It contains all the necessary information for the interpolation

    Interpolation :
    See http://docs.scipy.org/doc/scipy-0.14.0/reference/generated/scipy.interpolate.interp2d.html

    Code source :
    https://github.com/scipy/scipy/blob/master/scipy/interpolate/interpolate.py
    '''

    #1)
    xfake = np.arange(0, 10, 1)
    yfake = np.arange(0, 10, 1)
    xx, yy = np.meshgrid(xfake, yfake)
    zfake = np.zeros_like(xx)

    pixel_to_freqVert = interp2d(
        xx,
        yy,
        zfake,
        bounds_error=False,
        fill_value=None
        )

    pixel_to_freqHoriz = interp2d(
        xx,
        yy,
        zfake,
        bounds_error=False,
        fill_value=None
        )

    #2)
    tck_horiz = np.load('interpolating_coeff_HORIZ.npy')
    tck_vert = np.load('interpolating_coeff_VERT.npy')
    pixel_to_freqHoriz.tck =  tck_horiz
    pixel_to_freqVert.tck = tck_vert

    return pixel_to_freqHoriz, pixel_to_freqVert
