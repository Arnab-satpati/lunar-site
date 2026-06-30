import proj4 from 'proj4';
import { register } from 'ol/proj/proj4';
import { get as getProjection } from 'ol/proj';

/**
 * Moon Polar Stereographic South Pole projection.
 * CRS from the DFSAR GeoTIFF:
 *   PROJCS["POLARSTEREOGRAPHIC MOON",
 *     GEOGCS["GCS_MOON",
 *       DATUM["D_MOON", SPHEROID["MOON_polarRadius", 1737400, 0]],
 *       PRIMEM["Reference_Meridian", 0], UNIT["degree", 0.0174532925199433]
 *     ],
 *     PROJECTION["Polar_Stereographic"],
 *     PARAMETER["latitude_of_origin", -90],
 *     PARAMETER["central_meridian", 0],
 *     PARAMETER["false_easting", 0],
 *     PARAMETER["false_northing", 0],
 *     UNIT["metre", 1]
 *   ]
 *
 * Compatible with NASA Moon Trek PolarStereographic_Moon:
 *   PROJCS["PolarStereographic_Moon",
 *     GEOGCS["GCS_Moon",
 *       DATUM["D_Moon", SPHEROID["Moon", 1737400.0, 0.0]],
 *       PRIMEM["Reference_Meridian", 0.0], UNIT["Degree", 0.0174532925199433]
 *     ],
 *     PROJECTION["Stereographic_South_Pole"],
 *     PARAMETER["false_easting", 0.0], PARAMETER["false_northing", 0.0],
 *     PARAMETER["central_meridian", 0.0], PARAMETER["standard_parallel_1", -90.0],
 *     UNIT["Meter", 1.0]
 *   ]
 *
 * Verified: Landing Site #1 (-87.3448, 13.4454) → SPS (18724.49, 78321.83) m
 */
export const MOON_GEODETIC_CODE = 'MOON_GEO';
export const MOON_GEODETIC_PROJ4 = '+proj=longlat +R=1737400 +no_defs';

export const MOON_STEREO_CODE = 'MOON_SPS';

export const MOON_STEREO_PROJ4 = '+proj=stere +lat_0=-90 +lon_0=0 +x_0=0 +y_0=0 +R=1737400 +units=m +no_defs';

export const MOON_WORLD_EXTENT_DEGREES: [number, number, number, number] = [-180, -90, 180, 90];

/**
 * Approximate MOON_SPS world extent in meters.
 * At the south pole, the stereographic projection covers roughly
 * ±300km in X and ±200km in Y for the south polar region.
 * We set a generous extent so OpenLayers doesn't clip.
 */
export const MOON_STEREO_WORLD_EXTENT: [number, number, number, number] = [-400000, 0, 400000, 250000];

export function registerMoonProjections() {
  proj4.defs(MOON_GEODETIC_CODE, MOON_GEODETIC_PROJ4);
  proj4.defs(MOON_STEREO_CODE, MOON_STEREO_PROJ4);
  register(proj4);

  const geoProj = getProjection(MOON_GEODETIC_CODE);
  if (geoProj) {
    geoProj.setExtent(MOON_WORLD_EXTENT_DEGREES);
    geoProj.setWorldExtent(MOON_WORLD_EXTENT_DEGREES);
  }

  const proj = getProjection(MOON_STEREO_CODE);
  if (proj) {
    proj.setExtent(MOON_STEREO_WORLD_EXTENT);
    proj.setWorldExtent(MOON_STEREO_WORLD_EXTENT);
  }

  return proj;
}
