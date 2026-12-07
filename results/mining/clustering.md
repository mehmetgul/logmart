| source   | kind       | method              |   precision |   recall |    f1 |
|:---------|:-----------|:--------------------|------------:|---------:|------:|
| hdfs     | block      | PCA (k=6, Q-stat)   |       0.997 |    0.962 | 0.979 |
| hdfs     | block      | k-means (k=8, dist) |       0.768 |    0.965 | 0.855 |
| bgl      | fixed_1h   | PCA (k=47, Q-stat)  |       0.220 |    0.856 | 0.350 |
| bgl      | fixed_1h   | k-means (k=8, dist) |       0.215 |    0.886 | 0.347 |
| bgl      | sliding_6h | PCA (k=47, Q-stat)  |       0.463 |    0.869 | 0.604 |
| bgl      | sliding_6h | k-means (k=8, dist) |       0.458 |    0.993 | 0.627 |
