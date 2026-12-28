#!/bin/bash
# writes output/<course file>.html for every course file; run from the repository root
mkdir -p output
for f in courses/*.xml
do
	course=`basename "$f"`
	course="${course%.*}"
	echo "processing $course"
	xsltproc transformations/syllabus-to-html.xsl $f > output/$course.html
	if [ $? -eq 0 ]; then
 	   	echo "$f was processed"
	else
	    	echo "*** $f failed to process"
		exit
	fi
done  
