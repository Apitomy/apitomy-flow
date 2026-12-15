package io.apitomy.flow.model;

import com.fasterxml.jackson.annotation.JsonSetter;
import com.fasterxml.jackson.annotation.Nulls;

/**
 * Canvas position of a node. Absent or null coordinates deserialize to {@code 0}.
 *
 * @param x the horizontal coordinate
 * @param y the vertical coordinate
 */
public record Position(@JsonSetter(nulls = Nulls.AS_EMPTY) double x, @JsonSetter(nulls = Nulls.AS_EMPTY) double y) {}
