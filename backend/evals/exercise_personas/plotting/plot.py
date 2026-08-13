#!/usr/bin/env python3

import os

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

data_files = os.listdir("data")
for df in data_files:
    infile = f"data/{df}"
    outfile = f"plots/{df.replace('.txt', '.png')}"

    data = pd.read_csv(infile, sep='\t', index_col=0)
    if df in {"category.txt", "overall.txt", "persona.txt"}:
        data = data.rsub(100)

    ax = sns.heatmap(data, annot=True, cmap="viridis", fmt="g")

    # plt.xticks(rotation=90)
    ax.set_ylabel(None)
    plt.tight_layout()

    plt.savefig(outfile, dpi=600)
    plt.close()
