/**
 * NASA Moon Trek proxy route.
 * Proxies requests to NASA's ArcGIS ImageServer with correct WKT SR.
 * OpenLayers sends MOON_SPS as SRID but NASA requires WKT.
 * This proxy intercepts and replaces the SR parameters.
 */
import {NextRequest, NextResponse} from 'next/server';

const NASA_BASE = 'https://trek.nasa.gov/moon/trekarcgis/rest/services/LRO_WAC_Mosaic_SPole60_100m_v02/ImageServer/exportImage';

const NASA_SPS_WKT = 'PROJCS["PolarStereographic_Moon",GEOGCS["GCS_Moon",DATUM["D_Moon",SPHEROID["Moon",1737400.0,0.0]],PRIMEM["Reference_Meridian",0.0],UNIT["Degree",0.0174532925199433]],PROJECTION["Stereographic_South_Pole"],PARAMETER["false_easting",0.0],PARAMETER["false_northing",0.0],PARAMETER["central_meridian",0.0],PARAMETER["standard_parallel_1",-90.0],UNIT["Meter",1.0]]';

export async function GET(request: NextRequest) {
  const {searchParams} = request.nextUrl;

  // Get all params from the OpenLayers request
  const bbox = searchParams.get('BBOX') || searchParams.get('bbox');
  const size = searchParams.get('SIZE') || searchParams.get('size') || '1024,1024';
  const format = searchParams.get('FORMAT') || searchParams.get('format') || 'png';
  const transparent = searchParams.get('TRANSPARENT') || searchParams.get('transparent') || 'false';
  const dpi = searchParams.get('DPI') || searchParams.get('dpi') || '90';

  if (!bbox) {
    return NextResponse.json({error: 'BBOX parameter required'}, {status: 400});
  }

  // Always use WKT-based spatial reference regardless of what OpenLayers sends
  const params = new URLSearchParams({
    BBOX: bbox,
    BBOXSR: NASA_SPS_WKT,
    IMAGESR: NASA_SPS_WKT,
    SIZE: size,
    FORMAT: format,
    F: 'image',
    TRANSPARENT: transparent,
    DPI: dpi,
  });

  const url = `${NASA_BASE}?${params.toString()}`;

  try {
    const resp = await fetch(url, {
      headers: {
        'User-Agent': 'ISRO-Hackathon/1.0',
      },
    });

    if (!resp.ok) {
      return NextResponse.json({error: `NASA returned ${resp.status}`}, {status: resp.status});
    }

    const contentType = resp.headers.get('content-type') || 'image/png';
    const body = await resp.arrayBuffer();

    return new NextResponse(body, {
      status: 200,
      headers: {
        'Content-Type': contentType,
        'Cache-Control': 'public, max-age=86400, s-maxage=86400',
        'Access-Control-Allow-Origin': '*',
      },
    });
  } catch (err: any) {
    return NextResponse.json({error: err.message}, {status: 502});
  }
}
