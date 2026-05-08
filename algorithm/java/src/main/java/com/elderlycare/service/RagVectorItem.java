package com.elderlycare.service;

import com.github.jelmerk.knn.Item;
import java.io.Serializable;

public record RagVectorItem(
        Integer id,
        float[] vector) implements Item<Integer, float[]>, Serializable {

    @Override
    public int dimensions() {
        return vector == null ? 0 : vector.length;
    }
}
