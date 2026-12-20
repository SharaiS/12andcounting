"""Checks that the labels, corrections and road files still fit together. Run from the repo folder: python check_data.py"""
import sys
import geopandas as gpd
import pandas as pd
from classify import CATEGORIES, GENDERS, STREET_TYPES_PATTERN, apply_labels

labels = pd.read_csv('classified.csv')
original = pd.read_csv('gender_data/classified_original.csv')
corrections = pd.read_csv('gender_data/label_corrections.csv')
roads = gpd.read_file('ams_roads/amsterdam_roads1.shp', ignore_geometry=True)
merged = gpd.read_file('classified_amsroads/updated_ams_roads.shp', ignore_geometry=True)

rebuilt = apply_labels(original, corrections)
cols = ['road_name', 'gender', 'classification']
road_names = roads['ROAD_NAME'].str.replace(STREET_TYPES_PATTERN, r' \1', regex=True)
shp = merged.assign(road_name=merged['road_name'].str.strip()).set_index('road_name').sort_index()
csv = labels.assign(road_name=labels['road_name'].str.strip()).set_index('road_name').sort_index()

checks = {
    'classified.csv has 5469 rows': len(labels) == 5469,
    'road names are unique': labels['road_name'].is_unique,
    'no empty values': not labels[cols].isna().any().any(),
    'gender uses only ' + '/'.join(GENDERS): labels['gender'].isin(GENDERS).all(),
    'classification uses only ' + '/'.join(CATEGORIES): labels['classification'].isin(CATEGORIES).all(),
    'human if and only if male or female': ((labels['classification'] == 'human') == labels['gender'].isin(['male', 'female'])).all(),
    'original labels + corrections = classified.csv': rebuilt[cols].equals(labels[cols]),
    'every road segment has a label': road_names.isin(labels['road_name']).all(),
    'every label has a road': labels['road_name'].isin(road_names).all(),
    'classified shapefile matches classified.csv': shp.index.equals(csv.index)
        and (shp['gender'] == csv['gender']).all() and (shp['classifica'] == csv['classification']).all(),
}
for name, ok in checks.items():
    print('PASS' if ok else 'FAIL', name)
sys.exit(0 if all(checks.values()) else 1)
