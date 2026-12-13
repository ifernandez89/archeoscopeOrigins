"""Export unlabelled optical imagery and candidate eligibility, never model picks."""
import numpy as np
from discovery_acquire import CACHE,OUT,D,CRS,center,se
from discovery_evaluate import verified


def export():
    import planetary_computer as pc
    import pystac_client
    catalog=pystac_client.Client.open(se.STAC_API)
    for name,region in verified().items():
        dest=CACHE/"review"/name
        dest.mkdir(parents=True,exist_ok=True)
        mask=np.zeros((100,100),dtype=int)
        mask.flat[region["eligible"]]=1
        np.savetxt(dest/"eligible.csv",mask,fmt="%d",delimiter=",")
        np.savetxt(dest/"ids.csv",np.arange(10000).reshape(100,100),fmt="%d",delimiter=",")
        x,y=center(name)
        for year in D["years"]:
            scene=se.read_json(OUT/"scenes.json")[name][f"s2_{year}"]
            item=next(catalog.search(collections=["sentinel-2-l2a"],ids=[scene]).items())
            path=dest/f"{year}.tif"
            if path.exists():
                continue
            with se.rio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",GDAL_HTTP_TIMEOUT=45):
                with se.rio.open(pc.sign(item.assets["visual"].href)) as src:
                    from rasterio.warp import reproject,Resampling
                    transform=se.rio.transform.from_origin(x-2500,y+2500,10,10)
                    rgb=np.zeros((3,500,500),dtype="uint8")
                    for k in range(3):
                        reproject(se.rio.band(src,k+1),rgb[k],dst_crs=CRS,dst_transform=transform,
                                  resampling=Resampling.nearest)
                    if not rgb.any():
                        raise ValueError("Empty RGB image")
                    with se.rio.open(path,"w",driver="GTiff",width=500,height=500,count=3,dtype="uint8",
                                     crs=CRS,transform=transform,photometric="RGB") as dst:
                        dst.write(rgb)
            print(name,year,flush=True)


if __name__=="__main__":
    export()
