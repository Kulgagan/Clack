import React from "react";
import { Composition, Still } from "remotion";
import { Billboard } from "./Billboard";

export const FPS = 24, W = 1920, H = 804;
export const Root: React.FC = () => <>
  <Still id="Billboard4K" component={Billboard} width={3840} height={1607} />
  <Still id="Billboard" component={Billboard} width={W} height={H} />
</>;
