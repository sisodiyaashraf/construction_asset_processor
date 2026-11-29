import sys, os
sys.path.insert(0, os.path.abspath("."))
import cv2, numpy as np

im = cv2.imread('excavater/excavator_custom_manual_name.png')
h, w = im.shape[:2]
gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
# Invert white background
_, mask = cv2.threshold(gray, 245, 255, cv2.THRESH_BINARY_INV)

# Find connected components of the foreground
num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(mask)
print(f"Num components: {num_labels}")
for i in range(1, num_labels):
    bx, by, bw, bh, area = stats[i]
    print(f"Component {i}: bbox=({bx}, {by}, {bw}, {bh}), area={area}")
