"""OPTIONAL - the same analytics as step 2, written for Apache Spark.

Shows how the project scales from one laptop to a Hadoop/Spark cluster:
the code is identical whether the lake holds 5 MB or 5 TB.

Needs:  pip install pyspark   (and Java 11/17 installed)
Run:    python pipeline/spark_job.py
On a cluster: spark-submit pipeline/spark_job.py --lake hdfs:///agri/lake
"""
import argparse
import sys
import time
from pathlib import Path

from pyspark.sql import SparkSession, functions as F
from pyspark.sql.window import Window

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agrisense import LAKE  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--lake", default=str(LAKE))
args = ap.parse_args()

spark = (SparkSession.builder.appName("AgriSense-BigData")
         .config("spark.sql.shuffle.partitions", "8").getOrCreate())
spark.sparkContext.setLogLevel("WARN")
t0 = time.time()

prod = spark.read.parquet(f"{args.lake}/crop_production")   # schema + partitions discovered automatically
print(f"Records: {prod.count():,}   partitions on disk: {prod.rdd.getNumPartitions()}")

# 1. Top crops by cumulative area (a classic group-by / reduce)
(prod.groupBy("Crop")
     .agg(F.sum("Area").alias("area"), F.sum("Production").alias("production"))
     .withColumn("yield_t_ha", F.round(F.col("production") / F.col("area"), 2))
     .withColumn("area_Mha", F.round(F.col("area") / 1e6, 1))
     .orderBy(F.desc("area")).select("Crop", "area_Mha", "yield_t_ha").show(10, truncate=False))

# 2. Partition pruning: Spark reads ONLY the Karnataka folder
ka = prod.where(F.col("State_Name") == "Karnataka")
(ka.where(F.col("Crop") == "Rice").groupBy("District_Name")
   .agg(F.round(F.sum("Production") / F.sum("Area"), 2).alias("rice_yield"))
   .where(F.col("rice_yield").isNotNull())
   .orderBy(F.desc("rice_yield")).show(10))

# 3. Year-on-year yield change per district (window function)
w = Window.partitionBy("District_Name", "Crop", "Season").orderBy("Crop_Year")
trend = (prod.where(F.col("Crop") == "Rice")
             .withColumn("prev", F.lag("Yield_t_ha").over(w))
             .withColumn("change_pct", F.round((F.col("Yield_t_ha") / F.col("prev") - 1) * 100, 1)))
trend.groupBy("Crop_Year").agg(F.percentile_approx("change_pct", 0.5).alias("median_yoy_change_%")) \
     .orderBy("Crop_Year").show(20)

# 4. Soil/climate lab data: average conditions per crop
soil = spark.read.parquet(f"{args.lake}/soil_climate")
soil.groupBy("label").agg(*[F.round(F.avg(c), 1).alias(c) for c in
                            ["N", "P", "K", "temperature", "humidity", "ph", "rainfall"]]) \
    .orderBy("label").show(22)

# 5. Live IoT stream written by the server (if any readings exist yet)
stream_dir = Path(args.lake) / "sensor_stream"
if stream_dir.exists() and any(stream_dir.rglob("*.csv")):
    s = spark.read.option("header", True).option("inferSchema", True).csv(str(stream_dir))
    s.groupBy("date").agg(F.count("*").alias("readings"), F.round(F.avg("air_t"), 1).alias("avg_air_t"),
                          F.round(F.avg("hum"), 1).alias("avg_hum"),
                          F.round(F.avg("soil_pct"), 1).alias("avg_soil_pct")).orderBy("date").show()

print(f"Spark job finished in {time.time() - t0:.1f}s")
spark.stop()
