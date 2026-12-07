| dataset | model | weighting | P | R | F1 (±sd) |
|---|---|---|---|---|---|
| bgl:fixed_1h | DecisionTree | counts | 0.960 | 0.703 | 0.812 (±0.033) |
| bgl:fixed_1h | LogisticRegression | counts | 0.825 | 0.606 | 0.699 (±0.000) |
| bgl:fixed_1h | LinearSVM | counts | 0.900 | 0.341 | 0.495 (±0.000) |
| bgl:fixed_1h | RandomForest | tfidf+classweight | 0.935 | 0.502 | 0.653 (±0.007) |
| bgl:fixed_1h | XGBoost | tfidf+classweight | 0.896 | 0.386 | 0.539 (±0.022) |
| bgl:sliding_6h | DecisionTree | counts | 0.996 | 0.874 | 0.929 (±0.061) |
| bgl:sliding_6h | LogisticRegression | counts | 0.882 | 0.702 | 0.782 (±0.000) |
| bgl:sliding_6h | LinearSVM | counts | 0.788 | 0.279 | 0.412 (±0.000) |
| bgl:sliding_6h | XGBoost | tfidf+classweight | 0.974 | 0.710 | 0.822 (±0.006) |
| bgl:sliding_6h | RandomForest | tfidf+classweight | 0.959 | 0.718 | 0.821 (±0.007) |
| hdfs:block | DecisionTree | counts | 1.000 | 0.996 | 0.998 (±0.000) |
| hdfs:block | LinearSVM | counts | 1.000 | 0.992 | 0.996 (±0.000) |
| hdfs:block | LogisticRegression | counts | 1.000 | 0.991 | 0.996 (±0.000) |
| hdfs:block | RandomForest | tfidf+classweight | 1.000 | 0.998 | 0.999 (±0.000) |
| hdfs:block | XGBoost | tfidf+classweight | 1.000 | 0.998 | 0.999 (±0.000) |
