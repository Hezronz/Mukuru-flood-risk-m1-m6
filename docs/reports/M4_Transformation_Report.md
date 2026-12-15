---
title: "Milestone 4 — Transformation Report"
subtitle: "Georeferencing and coordinate transformation — Mukuru / Ngong River flood risk system"
date: "Generated 2026-12-08"
---

# 1. Summary

| item | result |
|---|---|
| Georeferencing model selected | polynomial order 2 (check-point RMSE 5.05 m) |
| Analysis CRS for all layers | EPSG:32737 WGS 84 / UTM 37S |
| UTM point scale factor at AOI centre | 1.000289 (0.0289% length, 0.0578% area) |
| Grid convergence at AOI centre | 0.0487° |
| Arc 1960 ↔ WGS 84 grid shift | 314.6 m (ΔE -97.1, ΔN 299.3) |
| Spread between PROJ datum operations | 7.6 m |
| Round-trip (forward + inverse) error | 0.381 mm |
| EGM2008 − EGM96 geoid difference | -0.096 m |

# 2. Georeferencing (control point method)

**Design.** A controlled experiment is used so that the true error is known. The Sentinel-2 true-colour image
was resampled into an *unreferenced* "scanned map" (950 × 640 px, ≈ 6.25 m per
pixel) using a known non-linear model: 7° rotation, shear and a quadratic "paper" distortion. Its pixel
coordinates carry no georeference, exactly like a scanned topographic sheet or an aerial photo.

**Ground control points.** 61 GCPs were taken from the M3 `dig_gcp_candidates` layer (road junctions,
one per 600 m cell, so they spread over the whole sheet). Their pixel positions were computed through the true
model and then perturbed with Gaussian **digitising noise σ = 0.7 px** (≈ 4.4 m)
to imitate clicking on the image. Points were split at random into **40 control** points
(used to fit) and **21 independent check** points (never used to fit).

**Models.** Polynomial transformations of order 1–3 were fitted by least squares,
\[ X = \sum_{i+j \le n} a_{ij} u^i v^j, \qquad Y = \sum_{i+j \le n} b_{ij} u^i v^j \]
and the RMSE is \( \sqrt{\tfrac{1}{n}\sum (\hat X - X)^2 + (\hat Y - Y)^2} \).

| order | set | n | coefficients | rmse_x_m | rmse_y_m | rmse_m | rmse_px | max_m |
|---|---|---|---|---|---|---|---|---|
| 1 | control | 40 | 3 | 46.07 | 16.59 | 48.97 | 7.83 | 110.49 |
| 1 | check | 21 | 3 | 51.71 | 29.59 | 59.58 | 9.53 | 96.22 |
| 2 | control | 40 | 6 | 3.61 | 3.02 | 4.71 | 0.75 | 10.82 |
| 2 | check | 21 | 6 | 3.33 | 3.80 | 5.05 | 0.81 | 10.63 |
| 3 | control | 40 | 10 | 3.26 | 2.71 | 4.24 | 0.68 | 9.36 |
| 3 | check | 21 | 10 | 3.96 | 4.97 | 6.35 | 1.02 | 14.36 |

**Interpretation.**
* The affine (1st-order) model cannot absorb the quadratic distortion: residuals of tens of metres.
* The 2nd-order model reduces the check RMSE to about the level of the digitising noise. That is the best possible
  result, because the noise cannot be modelled.
* The 3rd-order model fits the control points slightly *better* but the independent check points *worse*. That is
  over-fitting: more coefficients follow the noise. Control-point RMSE on its own (what the QGIS Georeferencer shows) is
  therefore optimistic. Model choice must use check points.
* The image was warped with the inverse order-2 polynomial (world → pixel, bilinear resampling) onto the project
  10 m grid. Pixel RMSE against the original image is 0.162 (reflectance-stretch units, 0–1) over
  99.4% of the grid.

![Georeferencing](../../outputs/maps/M4_georeferencing.png)

**Reproduce in QGIS.** Open *Layer ▸ Georeferencer*, load `data/processed/georef/scan_unreferenced.png`, *Load GCP
points* from `scan_unreferenced.png.points` (the QGIS format, with control points only), set *Transformation type* =
Polynomial 2, *Target CRS* = EPSG:32737, *Resampling* = bilinear, and run. All GCPs with their true positions,
noise and residuals are in `gcps.csv`.

# 3. Datum transformation: WGS 84 ↔ Arc 1960

Kenya's legacy cadastral and topographic maps (Survey of Kenya 1:2 500 – 1:50 000) use **Arc 1960** (Clarke 1880
ellipsoid), usually in UTM zone 37S, EPSG:21037. Any such map that is digitised for Mukuru must be transformed to WGS 84
before it can be combined with GPS or OSM data. PROJ (9.5.1) offers these operations:

| operation | accuracy_m | area_of_use |
|---|---|---|
| Arc 1960 to WGS 84 (1) | 35.00 | Kenya; Tanzania. |
| Arc 1960 to WGS 84 (3) | 15.00 | Tanzania - onshore. |
| Arc 1960 to WGS 84 (2) | 6.00 | Kenya - onshore. |
| Arc 1960 to WGS 84 (4) | 35.00 | Burundi. |
| Ballpark geographic offset from Arc 1960 to WGS 84 | -1.00 | World |

Applied to all 37,690 building points (EPSG:32737 → EPSG:21037):

| operation | accuracy_m | mean_dE_m | mean_dN_m | shift_m | shift_range_m |
|---|---|---|---|---|---|
| Arc 1960 to WGS 84 (1) | 35.00 | -95.66 | 302.37 | 317.14 | 0.01 |
| Arc 1960 to WGS 84 (3) | 15.00 | -91.06 | 303.88 | 317.23 | 0.02 |
| Arc 1960 to WGS 84 (2) | 6.00 | -97.05 | 299.25 | 314.60 | 0.01 |

* Selected operation: **unavailable until proj_trans is called**. PROJ chooses the operation with the best stated accuracy for the area. For Kenya
  that is the onshore Kenya variant (±6 m).
* The shift is a near-constant translation of about **315 m** (range across the AOI ≤ 0.02 m). The three
  operations disagree by up to 7.6 m, which is the realistic **transformation uncertainty**. It is
  larger than the S2 pixel and larger than the GCP noise.
* Round trip WGS 84 → Arc 1960 → WGS 84 returns within 0.381 mm, so the error is numerical only.

**Why it matters (datum blunder test).** If Arc 1960 grid coordinates are wrongly loaded as WGS 84 UTM 37S (both
are "UTM zone 37S" with similar-looking numbers), every feature moves 315 m. The 300 m river corridor then
counts 12,986 instead of 14,690 exposed buildings, and **12,798 buildings
(34.0%) change exposure class**. The shift is larger than the corridor width itself.

![Datum transformation](../../outputs/maps/M4_datum_transformation.png)

# 4. Map projection distortion

The study area centre (36.8800° E, -1.3150°) is ≈ 235 km west of the UTM 37
central meridian (39° E). Projection factors from `pyproj.Proj.get_factors`:

| projection | meridional scale k | areal scale | convergence |
|---|---|---|---|
| UTM 37S (EPSG:32737) | 1.000289 | 1.000578 | 0.0487° |
| Web Mercator (EPSG:3857) | 1.000263 | 1.000527 | 0° |

Measured quantities compared with geodesic values on the WGS 84 ellipsoid (pyproj `Geod`):

| quantity | UTM 37S (EPSG:32737) | geodesic (WGS 84 ellipsoid) | Web Mercator (EPSG:3857) | UTM error % | Mercator error % |
|---|---|---|---|---|---|
| Ngong River length (m) | 6,426.9010 | 6,425.0402 | 6,439.8891 | 0.0290 | 0.2311 |
| Road network length (m) | 309,552.5647 | 309,463.5375 | 310,550.3544 | 0.0288 | 0.3512 |
| AOI area (km²) | 18.4695 | 18.4589 | 18.5929 | 0.0578 | 0.7263 |
| 300 m corridor area (km²) | 3.8798 | 3.8776 | 3.9057 | 0.0580 | 0.7259 |
| AOI area in degrees² (EPSG:4326, meaningless) |  |  | 0.0015 |  |  |

UTM errors (≈ 0.03% in length, 0.06% in area) match the scale factor and are far below data uncertainty. On the
Mercator *sphere* formula, distortion grows with latitude. At this latitude it is only ≈ 0.03% from scale, but EPSG:3857
treats ellipsoidal coordinates as spherical, so the measured values are ~0.2–0.7% off. Area in EPSG:4326 is in square
degrees and cannot be used. This confirms the Milestone 1 decision: **store in EPSG:4326, measure in EPSG:32737**.

# 5. Vertical reference

| dataset | vertical datum |
|---|---|
| Copernicus GLO-30 | EGM2008 geoid (EPSG:3855) |
| SRTM / AWS Terrain Tiles | EGM96 geoid (EPSG:5773) |
| Geoid undulation N at AOI, EGM2008 | -16.121 m |
| Geoid undulation N at AOI, EGM96 | -16.025 m |
| Difference EGM2008 − EGM96 | -0.096 m |

The geoid models differ by only ≈ 0.10 m here. So the +2.4 m mean Copernicus − SRTM difference
(Data Quality Report) is **not** a datum effect. It comes from sensor and epoch differences (TanDEM-X 2011–2015 vs SRTM
2000; new buildings). Ellipsoidal (GPS) heights must be corrected by N ≈ -16.1 m before they
are compared with either DEM.

# 6. Transformations applied to the project data

| step | from | to | method |
|---|---|---|---|
| OSM vectors | EPSG:4326 | EPSG:32737 | `GeoDataFrame.to_crs` (PROJ: `+proj=pipeline +step +proj=unitconvert +xy_in=deg +xy_out=rad +step +proj=utm +zone=37 +south +ellps=WGS84`) |
| Copernicus DEM, WorldCover | EPSG:4326 (geographic grid) | EPSG:32737 30 m / 10 m | `rasterio.warp.reproject`, bilinear / nearest |
| Sentinel-2 | EPSG:32737 (native) | EPSG:32737 10 m | same CRS, grid already phase-aligned; B11 bilinear 20→10 m |
| SRTM tiles | EPSG:3857 | EPSG:32737 30 m | bilinear (Milestone 1) |
| Scanned map | pixel space | EPSG:32737 | GCP polynomial order 2 |
| Legacy maps | EPSG:21037 | EPSG:32737 | PROJ "unavailable until proj_trans is called" |

Example coordinates of the same points in the different systems:

| point | lon | lat | E_32737 | N_32737 | E_21037 | N_21037 | E_3857 | N_3857 |
|---|---|---|---|---|---|---|---|---|
| AOI centre | 36.880 | -1.315 | 264,104.623 | 9,854,552.534 | 264,007.571 | 9,854,851.789 | 4,105,462.791 | -146,397.994 |
| AOI SW | 36.855 | -1.330 | 261,323.002 | 9,852,891.037 | 261,225.949 | 9,853,190.298 | 4,102,679.833 | -148,068.221 |
| AOI NE | 36.905 | -1.300 | 266,886.308 | 9,856,213.969 | 266,789.256 | 9,856,513.219 | 4,108,245.808 | -144,727.756 |
