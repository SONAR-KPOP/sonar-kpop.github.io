import test from 'node:test';
import assert from 'node:assert/strict';
import {nodeDragPosition} from '../src/use-node-drag.js';

test('drag keeps the grabbed offset and clamps the node inside the canvas',()=>{
 const origin={x:100,y:80},start={x:115,y:75};
 assert.deepEqual(nodeDragPosition(origin,start,{x:125,y:95},300,200,20),{x:110,y:100});
 assert.deepEqual(nodeDragPosition(origin,start,{x:500,y:-50},300,200,20),{x:280,y:20});
});
