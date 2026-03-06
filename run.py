#!/usr/bin/env python
# -*- coding: utf-8 -*-
import subprocess
import sys
import glob
import os

os.chdir(os.path.dirname(os.path.abspath(__file__)))
main_file = glob.glob('waybetter*')[0]
with open(main_file, encoding='utf-8') as f:
    exec(f.read())
