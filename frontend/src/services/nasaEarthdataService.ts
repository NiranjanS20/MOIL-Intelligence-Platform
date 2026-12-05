// ==============================================================================
// MOIL NASA GIBS Open Satellite Imagery Providers (No client secrets)
// ==============================================================================
// Client-side VITE_NASA_EARTHDATA_TOKEN usage has been removed so no bearer
// token or credential is ever bundled into frontend/dist. Open NASA EOSDIS
// GIBS public WMTS tile layers remain available without client credentials.

export interface NasaTokenInfo {
  token: null;
  isValid: false;
  username: string;
  authType: string;
  lpDaacAuthorized: boolean;
  smapSoilMoistureActive: boolean;
  asterMineralSpectralActive: boolean;
  landsatThermalActive: boolean;
}

/**
 * Returns public non-secret NASA EOSDIS tile configuration (client tokens removed).
 */
export function getNasaEarthdataConfig(): NasaTokenInfo {
  return {
    token: null,
    isValid: false,
    username: 'Public EOSDIS WMS',
    authType: 'Open WMTS (No Client Token)',
    lpDaacAuthorized: false,
    smapSoilMoistureActive: false,
    asterMineralSpectralActive: false,
    landsatThermalActive: false,
  };
}

/**
 * NASA GIBS Open Satellite WMS / Tile Layer Providers (Earthdata EOSDIS)
 */
export const NASA_GIBS_TILE_PROVIDERS = {
  // NASA MODIS / Terra Land Surface Temperature (Thermal LST)
  lstThermal: {
    name: 'NASA EOSDIS Land Surface Temp (LST)',
    url: 'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/MODIS_Terra_Land_Surface_Temp_Day/default/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.png',
    attribution: '&copy; <a href="https://earthdata.nasa.gov/">NASA EOSDIS GIBS</a> / USGS',
  },
  // NASA Corrected Reflectance (True Color Surface)
  trueColor: {
    name: 'NASA EOSDIS Corrected Surface Reflectance',
    url: 'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_SNPP_CorrectedReflectance_TrueColor/default/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpg',
    attribution: '&copy; <a href="https://earthdata.nasa.gov/">NASA EOSDIS GIBS</a>',
  },
};
